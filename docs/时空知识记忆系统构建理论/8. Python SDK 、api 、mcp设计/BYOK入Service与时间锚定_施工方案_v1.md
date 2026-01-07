# BYOK 入 Service 与时间锚定（SDK/API/控制面）施工方案（V1）

> 状态：Draft（可施工，待实现）  
> 目标：把两条“写死的策略”落成可执行的接口/数据契约，作为后续 SDK 与服务端施工依据。  
> 策略基线（已定）：**BYOK 必须入 service**；**每条 turn 必须锚定 `timestamp_iso` 并与物理时间统一对齐**。

---

## 0. 一句话结论

1) **BYOK 不是“SDK 自己调 LLM”**，而是：用户在控制面配置 provider+key，数据面（Memory Service）在 Stage2/Stage3/（可选）QA 中统一调用 LLM。  
2) **时间不是装饰字段**：SDK 必须为每条 turn 自动填 `timestamp_iso`（RFC3339+offset），服务端记录 `server_received_at_utc` 并计算 `clock_skew_s`，图谱 TimeSlice 的物理锚来自该绝对时间。

---

## 1. 术语与边界

- **控制面（Control Plane）**：用户/租户管理（Makerkit 用户库 + 我们的 tenant/api_key_id 体系）、BYOK 配置、密钥托管、用量账单聚合。
- **数据面（Data Plane / Memory Service）**：对话 ingest/retrieval、Stage2 标注、Stage3 抽取建图、索引写入、检索编排。
- **SDK（`omem`）**：只负责标准化 turns、会话增量提交、检索调用；不持久化/透传用户密钥。

---

## 2. 决策（Hard Constraints）

### 2.1 BYOK 必须入 service（写死）

- Stage2（价值标注）、Stage3（事实抽取/建图/索引）、retrieval_qa（with_answer）中的 LLM 调用，**必须发生在数据面**。
- SDK 侧不得承担“抽取/建图”的 LLM 工作；否则数据面无法统一治理、可观测、计费与重试。

### 2.2 双路供给，但统一在 service 执行（写死）

- **优先 BYOK**：当用户在控制面配置了 BYOK，数据面按 `tenant_id + api_key_id` 解析到该用户的 provider 配置并调用。
- **平台代付兜底**：当 BYOK 未配置或被禁用时，数据面回落到平台托管 provider（付费服务）。

### 2.3 密钥安全（写死）

- 用户密钥不得出现在：
  - SDK 请求体/日志；
  - 网关/数据面响应；
  - 任何“可被业务日志采集”的字段里。
- 密钥必须：
  - 在控制面加密存储（KMS/Vault/envelope encryption）；
  - 支持轮换/吊销；
  - 有访问审计（谁在什么时候为哪个 tenant 解析/使用了哪个 credential）。

---

## 3. BYOK：控制面数据模型（建议最小集合）

> 目的：把“用户选择 provider+key”与“我们的 user/tenant/api_key_id”绑定成可解析的事实。

### 3.1 核心实体

- `Tenant`：`tenant_id`
- `ApiKey`：`api_key_id`（或 `subject`），映射到 tenant 与用户（Makerkit user）
- `LLMProviderProfile`：
  - `profile_id`
  - `provider`（openai/openrouter/anthropic/…）
  - `base_url`（可选）
  - `default_model`（可选）
  - `status`（active/disabled）
  - `created_at/updated_at`
- `LLMProviderCredential`（密钥/secret）：
  - `credential_id`
  - `profile_id`
  - `secret_ref`（指向密钥系统，不直接存明文）
  - `key_fingerprint`（hash 前缀，用于审计与去重）
  - `rotated_at`
  - `status`（active/rotated/revoked）
- `LLMBinding`（绑定关系）：
  - `tenant_id`
  - `api_key_id`（MVP 写死为该粒度；不支持 user_id 差异化）
  - `active_profile_id`
  - `active_credential_id`

### 3.2 解析原则（写死）

- 数据面解析 LLM 配置的输入只允许是：`tenant_id + api_key_id`。
- 数据面解析结果只包含：`provider + model + secret_ref (+ base_url/headers)`，不得包含明文 key。

---

## 4. BYOK：数据面执行模型（服务端怎么“用得起来”）

### 4.1 数据面必须具备的能力

- 一个 **LLMProviderResolver**（可缓存）：
  - 输入：`tenant_id, api_key_id, stage`
  - 输出：`provider_config`（含 `secret_ref`）或 `None`（表示走平台代付）
- 一个 **SecretLoader**（受控）：
  - 输入：`secret_ref`
  - 输出：`api_key`（仅在进程内短暂存在；严禁日志）
- 统一的 LLMAdapter 入口：
  - Stage2/Stage3/QA 调用都必须走同一层，便于超时/重试/计量/审计。

### 4.2 安全与可观测（必须落地）

- 内部调用链路（控制面 → 数据面）必须：
  - 使用内网认证（mTLS 或 internal key + allowlist）
  - 返回体严格脱敏
- 审计日志（结构化）必须包含：
  - `tenant_id, api_key_id, stage, provider, model, credential_fingerprint, request_id, timestamp`（可选：`user_id` 仅用于展示/审计，不参与 resolver 绑定）
  - 明文 key 永不入日志

---

## 4.3 MVP 安全验收 Checklist（可验收/可自动化）

> 目标：在 MVP 阶段实现“最小安全闭环”，把泄露半径压到可接受；同时为未来上 KMS/Vault 留出升级路径，避免破坏接口。

### A. SDK 不携带/不透传明文 key（必须）

- [ ] SDK（`omem`）的公开构造参数中不出现任何密钥字段：`api_key/secret/provider_key/openai_key/...`
- [ ] `POST /ingest/dialog/v1` 与 `POST /retrieval/dialog/v2` 的请求体 schema 中不存在可传递密钥的字段（只允许 `tenant_id/user_tokens/session_id/turns/...`）
- [ ] SDK 侧默认不支持“把 BYOK key 放进 header/body 透传给数据面”的行为（即使用户强行传入，也必须被拒绝或忽略）

验收方式（MVP）：
- Code review + grep：`rg -n \"api_key|secret|provider_key|openai_key|anthropic_key|openrouter_key\" omem -S` 结果应仅出现在**受控的服务端/控制面实现**（不在 SDK public API）。

### B. 服务端不落密钥日志（必须）

- [ ] access log 不记录 headers/body（至少不记录 `Authorization/X-API-Token/api-key` 等）
- [ ] 应用日志对 payload 做 redaction：任何日志行中不允许出现明文 key / bearer token
- [ ] 异常栈/trace 不打印 locals（或对 locals 进行 redaction），避免第三方 SDK 抛错时把 key 带出来

验收方式（MVP）：
- 从 **stdout/日志聚合** 检索（不依赖 `/var/log` 目录），结果必须为空（或全部为 `[REDACTED]`）：
  - Header/字段名：`Authorization` / `Bearer ` / `X-API-Token` / `x-api-key` / `api-key:` / `api_key` / `secret`
  - 典型密钥正则（MVP 覆盖面必须足够广，不能只覆盖 3 家）：
    - 通用：`Bearer\\s+[A-Za-z0-9._\\-]{20,}`（捕获意外落入日志的 bearer token/JWT）
    - 常见 `sk-` 系列：`sk-[A-Za-z0-9\\-_]{16,}`（OpenAI/OpenRouter/Anthropic/以及大量国内厂商兼容该前缀）
    - OpenRouter：`sk-or-v1-[A-Za-z0-9\\-_]+`
    - Anthropic：`sk-ant-[A-Za-z0-9\\-_]+`
- 若某 provider 的 key 前缀不稳定：验收以“字段级 redaction + header 级不落盘”为准（不要依赖前缀匹配）。

覆盖的 provider（MVP 建议目标清单）：
- 国内：Qwen（DashScope）、DeepSeek、Kimi（Moonshot）、GLM（智谱）、MiniMax
- 国外：OpenAI、Anthropic、OpenRouter、Gemini、Grok（xAI）

工程建议（MVP）：
- 统一一个 logging filter（redaction），对以下字段做替换：`authorization, x-api-token, api_key, secret, key`
- 结构化日志优先（JSON），并维护“字段白名单”，避免 `dict(body)` 全量落日志。

### C. 存储加密（必须，但允许 MVP 简化）

MVP 最小要求：
- [ ] 数据库存储必须是密文（不能是明文 key）
- [ ] 密文必须带版本前缀：例如 `v1:<cipher>`（为未来迁移留口）
- [ ] 主密钥必须支持轮换：至少 `CURRENT + PREVIOUS` 两把 key（读兼容，写只用 CURRENT；轮换不破坏既有数据）
- [ ] 明文 key 生命周期必须 ≤ 单次 LLM 调用（仅在进程内短暂存在）

验收方式（MVP）：
- 直连 DB 抽查：`secret_cipher` 字段必须为密文格式（不可逆、不可读）
- Code review：解密函数仅允许在 LLM 调用边界内部使用，不允许在 controller/serializer 中传播

### D. 权限边界（必须）

- [ ] 控制面 BYOK CRUD 只允许 internal network + internal auth（mTLS 或 internal key + allowlist）
- [ ] 数据面不暴露任何“读取密钥/返回明文”的 HTTP 端点
- [ ] `decrypt(...)` 只有一个受控调用点（LLMAdapter/SecretLoader），其他模块禁止 import/调用

验收方式（MVP）：
- 黑盒：从公网/SDK 尝试调用任何 credential 管理接口必须 403/404
- 白盒：静态扫描 `decrypt_credential` 的引用次数必须为 1（或限定集合）

### E. 可吊销（必须）

- [ ] credential 被标记为 `revoked/disabled` 后，数据面必须停止使用该 key，并按策略回落到“平台代付”（或直接拒绝写入，取决于产品策略）
- [ ] resolver 有缓存时，吊销生效延迟必须有上限（**MVP 写死 ≤300s**），并在文档中写死

验收方式（MVP）：
- 在控制面将某 credential 置为 revoked
- 在缓存 TTL 内外分别发起 ingest（MVP 默认 `resolver_cache_ttl_s=300`）
- 观察审计日志：应从 `byok` 路由切换为 `platform` 路由（或稳定拒绝）

### F. 结构化审计日志（MVP 建议就做，成本低）

> “做看板”可以推迟，但**先把审计事件打出来**，否则出事后等于瞎。

MVP 建议事件（写死为 1 个，便于落地与验收）：
- `byok.llm.call`：一次 LLM 调用一条审计事件（包含 resolved_route 与 call_status，避免“resolved 了但没用上”的歧义）

字段白名单（写死，禁止扩展为全量 dump）：
- `event, tenant_id, api_key_id, stage, provider, model, credential_fingerprint, request_id, timestamp, route(byok|platform), resolved(hit|miss|revoked|disabled|error), call_status(success|failed|skipped_no_config)`

---

## 5. 时间：SDK 必须锚定 `timestamp_iso`（并可校准）

### 5.1 SDK 输出契约（写死）

SDK 必须为每个 turn 填充：
- `timestamp_iso`：RFC3339，必须带 offset（例如 `2025-12-28T19:15:23+08:00` 或 `...Z`）

SDK 建议额外上报（放在 `client_meta` 或 per-turn `meta`）：
- `client_tz`：IANA 时区（如 `Asia/Shanghai`）
- `client_clock_source`：`device|manual|server_synced`
- `client_clock_skew_s_est`：SDK 估计的与 server 的偏差（可选）

> 备注：`timestamp_iso` 是“对话进入系统时的物理锚”，用于构建 TimeSlice 的 `t_abs_*`。

### 5.2 服务端接收与校准（写死）

数据面在接收 `/ingest/dialog/v1` 时必须记录（**以 commit/job 为粒度**）：
- `server_received_at_utc`（UTC now）
- `clock_skew_s = server_received_at_utc - first_turn.timestamp_utc`（取本次 commit 的首条有效 turn）
- `time_quality`（本次 commit）：
  - `trusted`：`|skew| ≤ 600s`
  - `suspect`：`|skew| > 600s`（设备漂移/换设备/明显不一致）
  - `logical_only`：本次 commit 的 turns 缺失 `timestamp_iso`
  - `imported`：`client_meta.import_mode=true`（历史导入/回放场景；跳过 skew 判定）

Session 级别汇总（聚合视图，用于检索决策）：
- `session.time_quality_summary`：取所有 commits 中 `time_quality` 的**最差值**
- 排序规则（写死）：`trusted < suspect < logical_only`；若 session 内 commits 全为 `imported` 则 summary=`imported`（否则 imported 不参与“最差”比较）

兼容性（Never break userspace）：
- 若 SDK/客户端缺失 `timestamp_iso`：服务端不得 400；但必须将该 session 标注为 `logical_only`，并在图里 `has_physical_time=false`（或等价字段）。

---

## 6. TimeSlice 现状（我们当前怎么建的）

当前对话图谱的时间链路是**确定性构建**（不是 LLM 抽取）：

- 每条 turn → 生成一个 Event：
  - `t_abs_start/t_abs_end` 来自 turn 的 `timestamp_iso`
  - 若 turn 无 `timestamp_iso` 且有 `reference_time_iso`，则用 `reference_time_iso + idx*interval` 补齐
- 每个 session → 生成一个 `TimeSlice(kind="dialog_session")`：
  - `t_abs_start/t_abs_end` 取 session 内首/末事件的绝对时间
  - 并连边：`TimeSlice -[:COVERS_EVENT]-> Event`、`TimeSlice -[:COVERS_SEGMENT]-> MediaSegment`

结论：**没有 `timestamp_iso` 就没有可靠 TimeSlice 物理锚**，时间窗检索与时间推理都会退化。

---

## 7. 施工计划（后续按此执行）

### Phase 1：SDK 时间锚定（必须最先做）
- SDK `append_turn()` 在调用方未提供时自动生成 `timestamp_iso`
- SDK 上报 `client_tz/client_clock_source`（至少 tz）
- 服务端记录 `server_received_at_utc/clock_skew_s/time_quality`

### Phase 2：控制面 BYOK 托管（密钥与绑定）
- 控制面实现 ProviderProfile/Credential/Binding 的 CRUD（含轮换/吊销）
- 密钥加密存储与审计

### Phase 3：数据面 BYOK 执行（Stage2/Stage3/QA 全覆盖）
- 数据面实现 provider resolver + secret loader
- Stage2/Stage3/QA 统一从 resolver 获取 LLM 配置（BYOK 优先，平台兜底）
- 用量计量与审计贯穿（tokens_missing 也要落账）

---

## 8. 风险与待确认（必须在施工前定稿）

- **密钥托管形态**：Vault/KMS/DB 加密的具体选型与权限边界。
- **BYOK 计费口径**：token 缺失/模型 cost map 缺失时如何计费（可先只计 tokens，暂不换算 $）。
- **时间异常策略**：当 `time_quality=suspect` 时，检索时间窗是否默认忽略该 session，还是允许但降权。

---

## 9. 可推迟项（技术债务卡片，写死触发点）

| 推迟项 | 技术债务触发点 | 偿还窗口（建议） |
|---|---|---|
| KMS/Vault 集成 | 租户数 > 100 或出现合规审计需求 | 企业版/SOC2 前 |
| 轮换自动化 UI | 首个用户手动轮换流程显著痛苦 | 用户反馈驱动 |
| 多租户独立主密钥 | 大客户要求密钥隔离 | 签企业合同前 |
| 完整审计看板/告警 | 出现任何可疑解析频率/安全事件 | 事件发生后立刻补齐 |
| 多 provider fallback | BYOK provider 大面积不可用且 SLA 要求 | 首次 SLA 前 |
