# SaaS → Service 接口说明书 (v1 决策落地版)

> **说明**：本文档基于 `Sealos_Saas/Saas_doc/SaaS到Service接口说明书.md` 与最终决策重构。  
> **状态**：**FINAL (待施工)**  
> **更新日期**：2026-01-03

---

## 0. 执行摘要 (Executive Summary)

### 0.1 目标与现状
我们正在将 SaaS Gateway 的后端从 Mock Core 迁移到真实的 **MOYAN Memory Service**。
当前链路存在鉴权死锁（无 JWKS）、SaaS→Service 头部未透传、以及 Scope/Tenant 不一致等阻断性问题。本方案旨在修复这些问题，打通 **SDK → Gateway → api-dev → Service** 的全链路。

### 0.2 核心决策表 (已锁定)
| 决策点 | 最终决定 | 业务价值 |
| :--- | :--- | :--- |
| **P1. 公钥验证** | **SaaS 提供 JWKS 端点** | 符合行业标准，支持密钥轮转，长期可维护。 |
| **P2. 租户 ID** | **Gateway 生成 `tenant_id` claim** | 保持 Service 底层纯净，不迁就上游非标字段。 |
| **P3. 权限范围** | **Gateway 签发 `memory.read/write`** | 遵循最小权限原则，修复越权漏洞。 |
| **P4. 安全签名** | **Phase 1 暂缓，Phase 2 启用** | 优先打通业务链路，避免过早优化导致联调阻塞。 |
| **P5. 链路追踪** | **SaaS 强制透传 `X-Request-Id`** | 确保全链路可观测性，拒绝运维黑盒。 |

### 0.3 里程碑规划
- **Phase 1 (本周)**：先打通链路（不强制 JWT、不启用签名），补齐 SaaS→Service headers。
- **Phase 2 (下周)**：启用 JWKS + JWT 校验 + scopes 对齐，必要时再开启写入签名。

---

## 1. 范围与前提

### 1.1 适用范围
本文档严格定义 **SaaS (Gateway / api-dev / Worker)** 到 **Service (Memory System)** 的内部接口契约。
SDK 到 SaaS 的外部接口规范请参阅 `SDK到SaaS到Mock接口说明书.md`。

### 1.2 物理链路
```mermaid
flowchart LR
    SDK -->|HTTPS| Gateway
    Gateway -->|Forward| API[api-dev / Worker]
    API -->|Internal HTTP| Service[Memory Service]
```

### 1.3 当前现状与差距（事实基线）
- api-dev/Worker 仍在调用 Mock Core（未切到真实 Service）。  
- api-dev 调用 Core 时未透传 `X-Tenant-Id` / `X-Request-Id` / `X-API-Token`。  
- Worker 调用 Mock Core 时只带 `X-API-Token`，未带 `X-Tenant-Id` / `X-Request-Id`。  

> 结论：切到真实 Service 前，必须补齐 SaaS → Service headers 与鉴权链路。

---

## 2. 角色与职责 (Roles & Responsibilities)

| 角色 | 职责 (Do's) | 禁区 (Don'ts) |
| :--- | :--- | :--- |
| **Gateway** | 1. **对外鉴权**：验证 API Key 或 Bearer Token。<br>2. **身份转换**：签发 Internal JWT (RS256)，包含 `tenant_id` 与标准 scopes。<br>3. **公钥分发**：暴露 `/.well-known/jwks.json`。<br>4. **路由清洗**：剥离 `/api/v1` 前缀并转发到 api-dev。 | 1. **修改 Body**：禁止解析或修改请求体（防 Content-Length 错误）。<br>2. **透传脏数据**：禁止透传外部的 `X-Tenant-ID` 或 `X-API-Token`。 |
| **api-dev** | 1. **字段补全**：解析 Body，注入 `user_tokens`、`client_meta`。<br>2. **Header 透传**：透传 `X-API-Token` (JWT)、`X-Tenant-Id`、`X-Request-Id`。<br>3. **逻辑转发**：根据业务逻辑调用 Service 对应端点。 | 1. **自行生成 JWT**：必须使用 Gateway 注入的 Token。<br>2. **丢失 Trace ID**：禁止生成新的 Request ID。 |
| **Worker** | 1. **异步处理**：从 OSS 拉取文件。<br>2. **调用 Service**：构造与 api-dev 相同的标准请求调用 Service。<br>3. **状态回写**：更新 SaaS 数据库中的作业状态。 | 同 api-dev。 |
| **Service** | 1. **鉴权校验**：验证 JWT 签名 (via JWKS) 与 Scopes。<br>2. **租户隔离**：基于 `tenant_id` 强制隔离数据。<br>3. **业务执行**：Ingest / Retrieval / Graph Ops。 | 1. **依赖非标字段**：不读取 `tid` 或 `test_user`。<br>2. **公网暴露**：只在内网服务，不直接对公网开放。 |

---

## 3. 接口清单 (Internal Interface List)

SaaS 服务端仅允许调用 Service 的以下端点：

| 方法 | 路径 | 功能 | 权限要求 (Scope) |
| :--- | :--- | :--- | :--- |
| **POST** | `/ingest/dialog/v1` | 对话历史入库 (Async Job) | `memory.write` |
| **POST** | `/retrieval/dialog/v2` | 对话检索 (Sync) | `memory.read` |
| **GET** | `/ingest/jobs/{job_id}` | 查询入库任务状态 | `memory.read` |
| **GET** | `/ingest/sessions/{session_id}` | 查询会话状态（可选，暂不接入） | `memory.read` |

> **注意**：其他管理接口（`/write`, `/delete`, `/config/*`）严禁 SaaS 业务侧调用，仅供运维工具使用。

---

## 4. Header 与鉴权契约 (The Contract)

### 4.1 Phase 1 (先打通，不强制 JWT)
API-Dev / Worker 调用 Service 时，**必须**携带以下 Headers：

| Header 名 | 值来源 | 必填性 | 说明 |
| :--- | :--- | :--- | :--- |
| `Content-Type` | `application/json` | ✅ **必须** | |
| `X-Tenant-Id` | SaaS 解析结果 | ✅ **必须** | Service 在 `auth=false` 时强制要求 |
| `X-Request-Id` | Gateway 生成 | ✅ **必须** | 全链路追踪 ID |
| `X-API-Token` | Gateway 注入 | 透传 | 先透传，为 Phase 2 做准备 |
| `Authorization` | 从请求剔除 | 🚫 **禁止** | 防止混淆 |

Service 配置（Phase 1）：
- `auth.enabled=false`
- `signing.required=false`

### 4.2 Phase 2 (JWT + JWKS + scopes)
API-Dev / Worker 调用 Service 时，**必须**携带以下 Headers：

| Header 名 | 值来源 | 必填性 | 说明 |
| :--- | :--- | :--- | :--- |
| `Content-Type` | `application/json` | ✅ **必须** | |
| `X-API-Token` | Gateway 注入的 JWT | ✅ **必须** | Service 通过 JWKS 验签 |
| `X-Tenant-Id` | SaaS 解析结果 | ✅ **必须** | 排障与兜底字段 |
| `X-Request-Id` | Gateway 生成 | ✅ **必须** | 全链路追踪 ID |
| `Authorization` | 从请求剔除 | 🚫 **禁止** | 防止混淆 |
| `X-Signature*` | 网关/服务间约定 | 可选 | 若启用写入签名 |

> **JWT 规范（Phase 2）**：
> *   `iss`: "qbrain-gateway"
> *   `aud`: "qbrain-data"
> *   `sub`: `<account_id>` (UUID)
> *   `sid`: `<api_key_id>` (UUID, 可选)
> *   `tenant_id`: `<account_id>` (UUID)
> *   `scopes`: `["memory.read", "memory.write"]`

> **签名规范（若启用）**：
> *   Headers: `X-Signature-Ts` + `X-Signature`
> *   Payload: `"{ts}.{path}.{raw_body}"`（`path` 不含 query）
> *   Algorithm: `HMAC-SHA256`，密钥使用租户级 secret 或默认 secret

### 4.3 当前差距快照（用于对齐）

**/ingest/dialog/v1**
| 项 | SaaS 当前 | Service 期望 | 差距 |
| --- | --- | --- | --- |
| Headers | `Content-Type` | `X-Tenant-Id`, `X-Request-Id`（Phase 1） | 缺失 |
| Headers | `Content-Type` | `X-API-Token`（Phase 2） | 缺失 |

**/retrieval/dialog/v2**
| 项 | SaaS 当前 | Service 期望 | 差距 |
| --- | --- | --- | --- |
| Headers | `Content-Type` | `X-Tenant-Id`, `X-Request-Id`（Phase 1） | 缺失 |
| Headers | `Content-Type` | `X-API-Token`（Phase 2） | 缺失 |

**/ingest/jobs/{job_id}（可选）**
| 项 | SaaS 当前 | Service 期望 | 差距 |
| --- | --- | --- | --- |
| 调用 | 未接入 | 允许调用 | 未接入 |
| Headers | 无 | `X-Tenant-Id`, `X-Request-Id`（Phase 1） | 缺失 |
| Headers | 无 | `X-API-Token`（Phase 2） | 缺失 |

**/ingest/sessions/{session_id}（可选）**
| 项 | SaaS 当前 | Service 期望 | 差距 |
| --- | --- | --- | --- |
| 调用 | 未接入 | 允许调用 | 未接入 |
| Headers | 无 | `X-Tenant-Id`, `X-Request-Id`（Phase 1） | 缺失 |
| Headers | 无 | `X-API-Token`（Phase 2） | 缺失 |

### 4.4 其他认证模式（当前不采用）
- **Static Token（单租户）**：`memory.api.auth.enabled=true` + `memory.api.auth.token` + `memory.api.auth.tenant_id`（环境变量 `MEMORY_API_TOKEN` / `MEMORY_API_TENANT_ID`），Header 使用 `X-API-Token`。
- **Token Map（多租户，无 JWT）**：`memory.api.auth.enabled=true` + `memory.api.auth.tokens`（支持 `{token: tenant_id}` 或数组形式），Header 使用 `X-API-Token`。

---

## 5. Schema 定义 (Schemas)

### 5.1 Ingest 请求体
**Endpoint**: `POST /ingest/dialog/v1`

| 字段 | 类型 | 值来源 | 说明 |
| :--- | :--- | :--- | :--- |
| `session_id` | string | SDK/Fallback | 若 SDK 未传，使用 Request-Id 填充。 |
| `turns` | array | SDK | 对话列表，保持 SDK 原样。 |
| `user_tokens` | string[] | SaaS (api-dev) | **强制注入**，值为 `["u:<account_id>"]`。 |
| `memory_domain` | string | SDK | 可选，默认为 "dialog"。 |
| `client_meta` | object | SaaS (api-dev) | 注入 `user_id`, `llm_api_key`, `memory_policy`。 |
| `commit_id` | string | SDK | 可选，用于幂等控制。 |
| `cursor` | object | SDK | 可选（`base_turn_id`）。 |
| `llm_policy` | string | SDK | 可选，默认 `require`。 |

### 5.2 Retrieval 请求体
**Endpoint**: `POST /retrieval/dialog/v2`

| 字段 | 类型 | 值来源 | 说明 |
| :--- | :--- | :--- | :--- |
| `query` | string | SDK | 用户查询文本。 |
| `user_tokens` | string[] | SaaS (api-dev) | **强制注入**，值为 `["u:<account_id>"]`。 |
| `topk` | int | SDK | 检索数量。 |
| `with_answer` | bool | SDK | 默认为 false（SaaS 侧建议关闭）。 |
| `client_meta` | object | SaaS (api-dev) | 同 Ingest。 |

其他可选字段（透传）：
- `memory_domain`, `run_id`, `strategy`, `debug`
- `task`, `llm_policy`, `backend`, `tkg_explain`
- `entity_hints`, `time_hints`

---

## 6. 决策点清单 (Decision Log)

以下决策已固化为本规范的一部分：

1.  **JWKS 部署**：Gateway 将在 `/.well-known/jwks.json` 提供 JWKS，并加入 public whitelist。Service 配置 `MEMORY_API_JWKS_URL` 指向此地址。
2.  **Tenant ID**：Gateway 在 JWT 中生成标准的 `tenant_id` claim。Service 保持默认配置 `tenant_claim="tenant_id"`。
3.  **Scopes**：Gateway 签发的 JWT 默认包含 `memory.read` 和 `memory.write`，不再使用 `test_user`。
4.  **Gateway 职责**：Gateway **只鉴权和转发 Header，不修改 Body**。Body 的字段补全由 Node.js 应用层 (api-dev) 负责，以避免 Content-Length 问题。
5.  **链路追踪**：`X-Request-Id` 被定义为**必须贯穿**的字段。

---

## 7. 风险与防线 (Risks & Safeguards)

| 风险点 | 级别 | 缓解措施 |
| :--- | :--- | :--- |
| **JWKS 死锁** | 🔴 高 | Gateway 必须将 `/.well-known/jwks.json` 加入 **Public Whitelist**，免鉴权访问。 |
| **Body 截断** | 🔴 高 | 禁止 Gateway 修改 Body 内容；由下游 api-dev 解析 JSON 后处理。 |
| **权限泄露** | 🟡 中 | Phase 1 不校验 scopes；Phase 2 初期可给 `memory.read/write`，后续按路径细化。 |
| **Tenant 篡改** | 🟡 中 | Service 优先信赖 JWT 中的 `tenant_id`，`X-Tenant-Id` Header 仅作路由参考。 |

---

## 8. 施工依据 (Construction Checklist)

### Phase 1: 基础链路打通（不强制 JWT / 不启用签名）

**Gateway**
- [ ] 1. 保持 `/api/v1` → api-dev 转发，不在 Gateway 修改 Body。

**API-Dev 修改 (`apps/api/src/index.js`)**
- [ ] 2. 在调用 Service 时显式透传：
    *   `X-API-Token`（如果存在）
    *   `X-Tenant-Id`（account_id）
    *   `X-Request-Id`（request_id）

**Worker 修改 (`apps/worker/src/index.js`)**
- [ ] 3. 在调用 Service 时显式透传：
    *   `X-API-Token`（internal_jwt）
    *   `X-Tenant-Id`（account_id）
    *   `X-Request-Id`（payload.request_id）

**Service 配置 (`MOYAN_AGENT_INFRA`)**
- [ ] 4. 保持：
    *   `MEMORY_API_AUTH_ENABLED=false`
    *   `MEMORY_API_SIGNING_REQUIRED=false`

验收：
- ingest/retrieval 200  
- Service 日志含 `X-Request-Id`

### Phase 2: 安全增强（JWT + JWKS + scopes + 签名）

**Gateway 修改 (`apps/gateway/src/index.js`)**
- [ ] 1. JWT payload 增加 `tenant_id`（保留 `tid` 可选）。
- [ ] 2. `scopes` 改为 `['memory.read', 'memory.write']`。
- [ ] 3. 新增 `/.well-known/jwks.json` 并加入 public whitelist。

**Worker 修改 (`apps/worker/src/index.js`)**
- [ ] 4. 使用与 Gateway 同一私钥签发 JWT，并补齐 `tenant_id` + `scopes`。

**Service 配置 (`MOYAN_AGENT_INFRA`)**
- [ ] 5. 修改配置：
    *   `MEMORY_API_AUTH_ENABLED=true`
    *   `MEMORY_API_JWKS_URL=http://gateway:4100/.well-known/jwks.json`
    *   `memory.api.auth.jwt.tenant_claim=tenant_id`
    *   `MEMORY_API_SIGNING_REQUIRED=true`（若启用签名）

验收：
- JWT 验签通过  
- scopes 满足 `memory.read/write`  
- （若启用签名）签名校验通过

---

## 9. 运维与可观测性 (Ops & Observability)

### 9.1 对外/内网接口边界
Service 服务应当部署在私有子网，仅接受来自 Gateway、API-dev 和 Worker 的入站流量。严禁暴露 8000 端口到公网。

对外（SaaS 对外 API，仅保留最小能力）：
- `POST /ingest/dialog/v1`
- `POST /retrieval/dialog/v2`
- `GET /ingest/jobs/{job_id}`（可选）

仅内网/运维（禁止对公网暴露）：
- `GET /health`
- `GET /metrics` / `GET /metrics_prom`
- `/config/*`（运行时配置）
- `/admin/*`（运维接口）
- 其他写操作与图谱接口（`/write/update/delete/graph/*` 等）

### 9.2 日志关联
所有组件 (Gateway, API, Service) 的日志输出中，**必须**包含 `request_id` 字段。
示例：`[INFO] [req-550e8400] Ingest job submitted successfully.`

### 9.3 监控指标
Service 暴露 `/metrics` 与 `/metrics_prom` 端点。当前指标为全局聚合（无 `tenant_id` 标签）；如需租户维度，请在 Gateway/API 的日志或监控侧按 `X-Tenant-Id` / `X-Request-Id` 做关联聚合。

---

## 附录 A: 历史决策备忘 (Decision Log Archive)

> 本节详细记录了架构设计过程中的关键分支选择、优劣势分析及最终决策理由，供后续回溯与对齐。

### P1. 公钥验证机制
**问题**：Service 如何验证 Gateway 签发的 JWT？
*   **选项 A (最终选择)**：**SaaS 提供 JWKS 端点**
    *   *优点*：符合 OIDC 行业标准，支持密钥轮转，无需重启 Service 即可更新密钥，架构长期演进友好。
    *   *缺点*：需要 Gateway 开发 JWKS 接口并维护。
*   **选项 B**：Service 配置静态公钥
    *   *优点*：落地最快，无需改 Gateway 代码。
    *   *缺点*：密钥轮转麻烦（需重启 Service），非标准化做法。
*   **决策理由**：虽然 A 方案短期成本略高，但 B 方案属于技术债。为了系统的长期正规化，决定在 Gateway 侧补齐 JWKS 能力。

### P2. Tenant ID 字段对齐
**问题**：JWT 中使用 `tid` 还是 `tenant_id`？
*   **选项 A (最终选择)**：**Gateway 生成 `tenant_id` claim**
    *   *优点*：对齐 Service 的默认配置与通用标准，语义清洗且明确。
    *   *缺点*：需修改 Gateway JWT 签发逻辑。
*   **选项 B**：Service 兼容 `tid`
    *   *优点*：无需改 Gateway。
    *   *缺点*：下游被迫迁就上游的非标命名，污染底层配置。
*   **决策理由**：数据清洗是网关的核心职责。保持 Service 底层的纯净性，由 Gateway 负责标准化。

### P3. 权限 Scopes 对齐
**问题**：SaaS 当前使用 `test_user`，Service 需要 `memory.read/write`。
*   **选项 A (最终选择)**：**Gateway 签发 `memory.read` + `memory.write`**
    *   *优点*：符合最小权限原则，修复了 `test_user` 这种临时 Scope 带来的安全漏洞。
    *   *缺点*：需修改 Gateway 逻辑。
*   **选项 B**：Service 放宽校验
    *   *优点*：改动小。
    *   *缺点*：权限护栏失效，安全底线被击穿。
*   **决策理由**：安全问题不容妥协。必须修复 Scope 语义。

### P4. 写入签名 (HMAC)
**问题**：是否立即启用 Body 签名校验？
*   **选项 A (最终选择)**：**Phase 1 暂缓，Phase 2 启用**
    *   *优点*：聚焦于先打通 HTTP 链路，避免因签名算法细节（如 body 序列化差异）阻塞联调。
    *   *缺点*：Phase 1 阶段缺少防重放/防篡改保护。
*   **选项 B**：立即启用
    *   *优点*：安全一步到位。
    *   *缺点*：开发联调复杂度高，容易掩盖基础网络/鉴权问题。
*   **决策理由**：过早优化是万恶之源。先跑通，再加固。

### P5. 链路追踪 (X-Request-Id)
**问题**：Request ID 由谁生成？
*   **选项 A (最终选择)**：**SaaS 强制透传**
    *   *优点*：确保从 SDK 到 SaaS 再到 Service 的全链路 Trace ID 唯一且连续，极大降低排障难度。
    *   *缺点*：需在 api-dev/worker 代码中显式处理 Header 透传。
*   **选项 B**：Service 自行生成
    *   *优点*：省事。
    *   *缺点*：链路断裂，无法关联 SaaS 侧日志与 Service 侧日志，运维黑盒。
*   **决策理由**：可观测性是分布式系统的底线能力。

### P6. 租户 Header (X-Tenant-Id)
**问题**：除了 JWT，是否需要显式传递 Tenant ID Header？
*   **选项 A (最终选择)**：**SaaS 注入 X-Tenant-Id**
    *   *优点*：纵深防御（Defense-in-Depth）。即使 Auth 关闭或出错，Service 仍有兜底校验；且便于中间件（Nginx/Kong）做租户路由。
    *   *缺点*：需修改调用代码。
*   **选项 B**：仅依赖 JWT
    *   *优点*：传输载荷小。
    *   *缺点*：解析前无法获取租户信息，缺乏冗余校验。
*   **决策理由**：增强系统的健壮性与可维护性。

### P7. 轮询权限粒度
**问题**：SDK Ingest 后立即轮询 Job，需要什么权限？
*   **选项 A (最终选择)**：**Gateway 默认签发 Read + Write**
    *   *优点*：务实选择。避免因复杂的路径/方法动态鉴权逻辑导致 SDK 轮询 403，快速打通业务。
    *   *缺点*：权限粒度较粗。
*   **选项 B**：按路径动态发放
    *   *优点*：权限精细。
    *   *缺点*：实现复杂，容易出错。
*   **决策理由**：在系统起步阶段，依靠强租户隔离已足够安全，无需过度设计权限粒度。

### P8 & P9. Body 修改与元数据注入
**问题**：`user_tokens` 和 `client_meta` 由谁注入？
*   **选项 A (最终选择)**：**由 api-dev / Worker (应用层) 负责**
    *   *优点*：**网关做薄，业务做厚**。避免 Gateway 修改 Body 导致 Content-Length 不一致的低级错误；业务逻辑内聚在应用层。
    *   *缺点*：无。
*   **选项 B**：由 Gateway (网关层) 负责
    *   *优点*：入口统一。
    *   *缺点*：Gateway 需要解析并重新序列化 Body，风险极高（JSON 解析漏洞、Length 错误、性能损耗）。
*   **决策理由**：架构分层原则——网关只管连接与鉴权，应用层管业务数据组装。

## 附录 B: 参考资源
- Service 原始 API 文档: `MOYAN_AGENT_INFRA/开发者API 说明文档.md`
- SaaS Gateway: `Sealos_Saas/Qbrain_Saas/apps/gateway/src/index.js`
- SaaS API: `Sealos_Saas/Qbrain_Saas/apps/api/src/index.js`
- SaaS Worker: `Sealos_Saas/Qbrain_Saas/apps/worker/src/index.js`
- Service 代码: `MOYAN_AGENT_INFRA/modules/memory/api/server.py`
- Service 配置: `MOYAN_AGENT_INFRA/modules/memory/config/memory.config.yaml`
- JWT 调试工具: [jwt.io](https://jwt.io)
