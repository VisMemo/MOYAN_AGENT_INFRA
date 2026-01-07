# SaaS 联调对接手册（SDK ↔ 控制面 ↔ Memory Service）

> 版本：v1.0  
> 最后更新：2025-12-29  
> 适用范围：MOYAN Memory（数据面）+ Sealos/Qbrain 控制面（网关 + 控制台 + 计量）  
> 目标：任何人拿到本文档，能精确完成 SDK → 控制面 SaaS → Memory Service 的联调与验收。

---

## 0. 核心结论（先看这一段）

1) **SDK 只对接网关（外网），不要直连 Memory**。  
2) **网关签发 internal JWT，并通过 `X-API-Token` 转发给 Memory**（RS256 + JWKS）。  
3) **Memory 以 `tenant_id` 作为租户硬隔离；以 JWT `sub` 作为 `api_key_id`**。  
4) **计量分三类**：request（网关）、llm/write（数据面），全部写入控制面 `/internal/usage/events`。  
5) **默认禁用 `with_answer=true`**，仅按 scope/plan 放开。  
6) **写入签名（HMAC）建议开启**，由网关注入 `X-Signature`，SDK 不参与。

---

## 1. 术语与 ID 对齐（必须统一）

| 概念 | 含义 | 控制面字段 | 数据面字段 | 必须一致的规则 |
|---|---|---|---|---|
| `tenant_id` | SaaS 租户（workspace） | `accounts.id` | JWT claim `tenant_id` | **Qbrain 中 `account_id` = tenant_id** |
| `public_api_key` | 对外明文 key | `api_keys.key_hash` | N/A | 明文只展示一次，库中只存 hash |
| `api_key_id` | key 的内部 ID | `api_keys.id` | JWT `sub` | **JWT sub 必须是 api_key_id** |
| `user_tokens` | 终端用户/子租户 | SDK 传入 | Memory 过滤 | SDK 必须提供，网关不可篡改 |
| `session_id` | 会话 ID | SDK 传入 | Memory ingest | 同一会话内幂等 |
| `commit_id` | ingest 幂等 key | SDK 传入 | Memory ingest | `(tenant_id, session_id, commit_id)` 唯一 |
| `request_id` | 链路追踪 | `X-Request-ID` | Memory request_id | 网关必须注入/透传 |
| `plan_id` | 套餐 | `plans.id` | JWT claim | 供数据面拉取 entitlement |
| `entitlement_version` | 权益版本 | `plans.version` | JWT claim | 用于缓存失效 |

**警告**：当前 Qbrain Gateway 的 JWT `sub` 默认是 account_id（错误），必须调整为 `api_key_id`，否则 BYOK/usage 都会错账。

---

## 2. 系统拓扑与信任边界

```mermaid
flowchart TB
  subgraph Dev[开发者侧]
    SDK[omem SDK] -->|HTTPS| GW[SaaS Gateway]
  end

  subgraph CP[控制面]
    CPAPI[Control Plane API]
    CPDB[(Postgres/Supabase)]
    GW --> CPAPI
    CPAPI --> CPDB
  end

  subgraph DP[数据面]
    MEM[Memory Server]
    QD[(Qdrant)]
    N4J[(Neo4j)]
    GW -->|Internal HTTPS| MEM
    MEM --> QD
    MEM --> N4J
    MEM -->|Usage Events| CPAPI
  end
```

**信任边界**：
- SDK 不可信（租户、scope、配额字段一律不可直接信任）。  
- 网关可信（签发 internal JWT）。  
- 控制面是真相源（Tenant/Key/Plan/Usage/Billing）。  
- Memory 只信任 internal JWT（不信任外部 `X-Tenant-ID`）。

---

## 3. 责任矩阵（严格职责分离）

**SDK**
- 只做业务调用：`append`/`commit`/`retrieve`/`poll job`  
- 必带：`user_tokens[]`、`commit_id`、`Authorization: Bearer <public_api_key>`  
- 重试：只重试 `429/503/504`（遵循 `Retry-After`）  
- 不传 provider/api_key/model（BYOK 明文禁止）

**网关（Gateway）**
- Public Surface 白名单（只开放 ingest/retrieval/job/session/health）  
- API Key 校验（hash 查询）  
- RPM/Body Size 限制  
- 签发 internal JWT（RS256）  
- 注入 `X-API-Token`、`X-Request-ID`、`X-Tenant-ID`  
- 记录 `request` usage 事件

**控制面 API**
- Tenant/Key/Plan/Entitlement/Usage 真相源  
- `/internal/usage/events` 入库（幂等）  
- `/internal/plans/:id` 提供 entitlement  
- usage_daily 聚合

**Memory Service**
- JWT 验签 + scope 二次校验  
- 执行写入/检索/抽取  
- 记录 llm/write usage 事件（WAL + flush）  
- 可选写入签名校验（HMAC）

---

## 4. Public Surface 与 Scope 映射（对外只开最小集）

**对外允许（SaaS）**

| 方法 | Path | Scope | 说明 |
|---|---|---|---|
| GET | `/health` | public | 探活 |
| POST | `/ingest/dialog/v1` | `memory.write` | 会话提交 |
| GET | `/ingest/jobs/{job_id}` | `memory.read` | 查询 job 状态 |
| GET | `/ingest/sessions/{session_id}` | `memory.read` | session 状态 |
| POST | `/retrieval/dialog/v2` | `memory.read` | 对话检索（默认 `with_answer=false`） |

**默认不对外开放（需企业版 + scope 白名单）**
- `/search`, `/graph/*`, `/write`, `/update`, `/delete`, `/config/*`, `/admin/*`

**数据面 scope 内置映射（见 `MOYAN_AGENT_INFRA/modules/memory/api/server.py`）**
- `memory.write`: `/ingest/dialog/v1`
- `memory.read`: `/retrieval/dialog/v2`, `/ingest/jobs/*`, `/ingest/sessions/*`
- `memory.admin`: `/write|/update|/delete|/config|/admin|/graph/v0/*`

## 4.1 内测统一 Scope 策略（当前）
- 内测阶段统一 scope 名称为 `test`。  
- `test` 表示 **包含 read + write 权限**（对外语义）。  
- 网关签发 internal JWT 时 **必须展开为** `scopes: ["memory.read","memory.write"]`，可附加 `test` 作为标签。  
- 数据面仍按 `memory.read/memory.write` 执行强校验（不新增代码映射）。  

---

## 5. 请求契约收束（SDK ↔ SaaS ↔ Service）

### 5.1 SDK → SaaS 请求头（外网）
- `Authorization: Bearer <public_api_key>`（必须）
- `Content-Type: application/json`（POST 必须）
- `X-Request-ID: <uuid>`（建议；若缺失网关生成）
- `X-Tenant-ID`（可带但不可信，网关必须忽略）

### 5.2 SaaS → Service 请求头（内网）
- `X-API-Token: <internal_jwt>`（必须）
- `X-Request-ID: <uuid>`（必须）
- `X-Tenant-ID: <tenant_id>`（必须，网关覆盖写入）
- `X-Principal-ApiKey-Id: <api_key_id>`（可选）
> 说明：请求体默认透传，仅在网关侧强制 `with_answer=false` 与 `commit_id` 校验。

### 5.3 `/ingest/dialog/v1` 最小体（SDK → SaaS）
```json
{
  "session_id": "sess_001",
  "user_tokens": ["user:42"],
  "turns": [
    {
      "turn_id": "t0001",
      "role": "user",
      "text": "你好",
      "timestamp_iso": "2025-01-01T10:00:00Z"
    }
  ],
  "commit_id": "uuid-or-stable-id"
}
```

### 5.4 `/ingest/dialog/v1` 完整体 + 默认值 + 校验规则
**顶层字段**
| 字段 | 类型 | 必填 | 默认 | 校验规则 |
|---|---|---|---|---|
| `session_id` | string | 是 | - | 非空 |
| `user_tokens` | string[] | 是 | - | 非空数组，元素去空格后非空 |
| `memory_domain` | string | 否 | `dialog` | 可选 |
| `turns` | object[] | 是 | - | 非空数组 |
| `commit_id` | string | 是 | - | **必填**，用于幂等（空值将拒收） |
| `cursor.base_turn_id` | string \| null | 否 | `null` | 可选 |
| `client_meta` | object \| null | 否 | `null` | 可选（时区/时钟来源/导入模式） |
| `llm_policy` | string | 否 | `require` | `require` 或 `best_effort` |

**turns[] 字段**
| 字段 | 类型 | 必填 | 默认 | 校验规则 |
|---|---|---|---|---|
| `turn_id` | string | 建议 | - | 同 session 内唯一 |
| `role` | string | 建议 | - | `user/assistant/tool/system` |
| `text` | string | 是 | - | 非空 |
| `timestamp_iso` | string | 建议 | - | RFC3339 |
| `name` | string | 否 | - | 可选 |
| `attachments` | object[] | 否 | - | 可选 |
| `meta` | object | 否 | - | 可选 |

### 5.5 `/retrieval/dialog/v2` 最小体（SDK → SaaS）
```json
{
  "query": "他喜欢什么？",
  "user_tokens": ["user:42"],
  "topk": 30,
  "with_answer": false
}
```

### 5.6 `/retrieval/dialog/v2` 完整体 + 默认值 + 校验规则
| 字段 | 类型 | 必填 | 默认 | 校验规则 |
|---|---|---|---|---|
| `query` | string | 是 | - | 非空 |
| `user_tokens` | string[] | 是 | - | 非空数组 |
| `memory_domain` | string | 否 | `dialog` | 可选 |
| `run_id` | string \| null | 否 | `null` | 可选 |
| `strategy` | string | 否 | `dialog_v2` | 可选 |
| `topk` | number | 否 | `30` | > 0 |
| `debug` | boolean | 否 | `false` | 可选 |
| `with_answer` | boolean | 否 | `false` | 内测强制 `false` |
| `task` | string | 否 | `GENERAL` | 可选 |
| `llm_policy` | string | 否 | `best_effort` | `require` 或 `best_effort` |
| `backend` | string | 否 | `tkg` | `tkg` 或 `memory` |
| `tkg_explain` | boolean | 否 | `true` | 可选 |
| `entity_hints` | string[] \| null | 否 | `null` | 可选 |
| `time_hints` | object \| null | 否 | `null` | 可选 |

**with_answer 内测规则**
- 正常使用 **必须为 `false`**。  
- `true` 仅允许 benchmark/评测；网关应拒绝或强制改写。  

### 5.7 `/ingest/jobs/{job_id}` 响应结构（完整体）
```json
{
  "job_id": "job_abc123",
  "session_id": "sess_001",
  "status": "COMPLETED",
  "attempts": { "stage2": 1, "stage3": 1 },
  "next_retry_at": null,
  "last_error": null,
  "metrics": { "archived_turns": 12, "kept_turns": 8 },
  "server_received_at_utc": "2025-01-01T02:00:05+00:00",
  "clock_skew_s": 5.0,
  "time_quality": "trusted"
}
```

### 5.8 `/ingest/sessions/{session_id}` 响应结构（完整体）
```json
{
  "session_id": "sess_001",
  "latest_job_id": "job_abc123",
  "latest_status": "COMPLETED",
  "cursor_committed": "t0007",
  "time_quality_summary": "trusted"
}
```

### 5.9 SaaS 校验规则（内测收束）
- `Authorization` 必须存在（缺失即 401）。  
- `user_tokens` 必须存在且非空。  
- `commit_id` **必须存在且非空**（内测强制）。若为 `null` 或空串，网关返回 `400 commit_id_required`。  
- `with_answer` 必须为 `false`（仅 benchmark 允许 true）。  
- `Content-Length` 超过上限直接 413（网关执行）。  

### 5.10 错误码与重试
| 状态码 | 语义 | SDK 行为 |
|---|---|---|
| 400 | invalid_request / commit_id_required | 立即失败 |
| 401 | missing/invalid api key | 立即失败 |
| 403 | insufficient scope / with_answer_forbidden | 立即失败 |
| 429 | rate limit | **重试**（遵循 `Retry-After`） |
| 413 | request too large | 立即失败 |
| 503/504 | 下游不可用/超时 | **重试** |

### 5.11 统一错误响应体（Gateway & Memory）
为避免 SDK 适配多个错误结构，网关需规范化错误响应体；数据面错误由网关统一包装。  
统一结构如下：
```json
{
  "error": {
    "code": "INSUFFICIENT_SCOPE",
    "message": "API Key scope insufficient for this operation",
    "request_id": "req_123"
  }
}
```
**字段约束**
- `error.code`：固定枚举（建议使用大写 snake case）。  
- `error.message`：可读文本。  
- `error.request_id`：与 `X-Request-ID` 一致（若缺失由网关生成）。  

### 5.12 错误归因与责任归属（内测）
- 401/invalid key：由网关产生（API Key 校验失败）。  
- 403/insufficient scope：优先由网关产生；若网关放行但数据面校验失败，需检查 internal JWT scopes。  
- 429：由网关限流产生（数据面不应对外直接限流）。  
- 503/504：网关转发异常或数据面高成本超时（需结合日志定位）。  

---

## 6. Gateway → Memory 对接契约（内网）

### 6.1 Internal JWT Claims（MUST）
```json
{
  "iss": "moyan-gateway",
  "aud": "moyan-data",
  "sub": "<api_key_id>",
  "tenant_id": "<tenant_id>",
  "scopes": ["memory.read", "memory.write"],
  "plan_id": "<plan_id>",
  "entitlement_version": 1,
  "iat": 1700000000,
  "exp": 1700000300
}
```
**硬约束**
- `exp - iat <= 300s`  
- `sub` 必须是 `api_key_id`（非 account_id）  
- `tenant_id` 必须存在（数据面 tenant 解析依赖）  
- 内测统一 scope 为 `test` 时，internal JWT 仍必须包含 `memory.read/memory.write`。  

### 6.2 Header 注入（MUST）
- `X-API-Token: <internal_jwt>`  
- `X-Request-ID: <uuid>`  
- `X-Tenant-ID: <tenant_id>`（覆盖外部传入）  
- `X-Principal-ApiKey-Id: <api_key_id>`（可选，便于日志对齐）  

**禁止透传**：外部 `Authorization`、`X-API-Key`。  

### 6.3 写入签名（HMAC，可选但强烈建议）
当数据面 `auth.signing.required=true`：
- Header：
  - `X-Signature-Ts: <unix_ts>`
  - `X-Signature: <hex_hmac>`
- 签名算法：
```text
payload = f"{ts}.{request_path}" + "." + raw_body_bytes
signature = hex(hmac_sha256(secret, payload))
```
- `secret` 由网关从控制面获取（默认 secret 或 tenant 专属 secret）。

### 6.4 Scope 二次校验
- 网关必须先校验 scope（快拒绝）。  
- 数据面必须再次校验 scope（防漏网）。  
- **注意**：Memory 对“无 scopes 的 token”默认放行（legacy），SaaS 必须确保 scopes 不为空。  

---

## 7. 控制面内部 API（必须实现）

### 7.1 拉取 Entitlement
`GET /internal/plans/{plan_id}?version={entitlement_version}`  
- 返回 `Entitlement` JSON（与 `SaaS控制面_顶层架构与计费用量策略_v1.md` 对齐）。  
- 数据面缓存 `(plan_id, entitlement_version)`，TTL≈300s。  
- 缓存 miss 且控制面不可达 → 数据面返回 `503`（宁可拒绝也不要放行无限制）。

### 7.2 用量事件写入
`POST /internal/usage/events`  
- 仅内网可达；支持 `X-Internal-Key` 或 `Authorization`。  
- 幂等：`usage_events.id` 全局唯一（`INSERT ... ON CONFLICT DO NOTHING`）。  

**请求体**
```json
{
  "events": [
    {
      "event_id": "req_xxx",
      "event_type": "request",
      "tenant_id": "t1",
      "api_key_id": "k1",
      "request_id": "req_123",
      "timestamp": "2025-01-01T10:00:00Z",
      "metrics": { "path": "/ingest/dialog/v1", "status": 200, "latency_ms": 120 }
    }
  ]
}
```

### 7.3 Usage 聚合
`POST /internal/usage/aggregate/daily`  
- 触发 `usage_daily` 聚合（建议由 cron/worker 调度）。  
- 聚合维度：tenant/day（可选 api_key_id 粒度）。

---

## 8. 用量计量（request / llm / write）

### 8.1 事件结构（统一 envelope）
- `event_id`：幂等主键  
- `event_type`：`request` / `llm` / `write`  
- `tenant_id`, `api_key_id`, `request_id`  
- `timestamp`（ISO8601）  
- `metrics`（事件详情）

### 8.2 event_id 生成规则（推荐）
| event_type | 建议 event_id |
|---|---|
| request | `hash(tenant_id + api_key_id + request_id)` |
| llm | `hash(tenant_id + api_key_id + (job_id or request_id) + stage + call_index)` |
| write | `hash(tenant_id + job_id + write)` |

**注意**：当前 Memory `write` 事件未显式提供 event_id（WAL 会生成随机 id）。如需强幂等，请补齐 deterministic id。

### 8.3 各事件示例
**request（网关）**
```json
{
  "event_id": "req_abc",
  "event_type": "request",
  "tenant_id": "t1",
  "api_key_id": "k1",
  "request_id": "req_123",
  "timestamp": "2025-01-01T10:00:00Z",
  "metrics": {
    "method": "POST",
    "path": "/ingest/dialog/v1",
    "status": 200,
    "latency_ms": 180,
    "bytes_in": 2048,
    "bytes_out": 512
  }
}
```

**llm（数据面）**
```json
{
  "event_id": "llm_abc",
  "event_type": "llm",
  "tenant_id": "t1",
  "api_key_id": "k1",
  "request_id": "req_123",
  "job_id": "job_abc",
  "session_id": "sess_001",
  "timestamp": "2025-01-01T10:00:05Z",
  "metrics": {
    "stage": "stage3",
    "provider": "openrouter",
    "model": "gpt-4o-mini",
    "prompt_tokens": 100,
    "completion_tokens": 50,
    "total_tokens": 150,
    "tokens_missing": false,
    "call_index": 0
  }
}
```

**write（数据面）**
```json
{
  "event_id": "write_abc",
  "event_type": "write",
  "tenant_id": "t1",
  "api_key_id": "k1",
  "request_id": "req_123",
  "job_id": "job_abc",
  "session_id": "sess_001",
  "timestamp": "2025-01-01T10:00:10Z",
  "metrics": {
    "archived_turns": 12,
    "kept_turns": 8,
    "graph_nodes_written": 6,
    "vector_points_written": 8
  }
}
```

### 8.4 计量维度（内测）
- 仅按 `tenant_id` 汇总用量（不区分 `api_key_id` / `user_tokens`）。  
- request/llm/write 事件仍可带 `api_key_id`，但控制台与报表阶段不使用。  
- `usage_daily` 以 tenant/day 为唯一聚合维度。  

---

## 9. 配额与限流执行点（网关 vs 数据面）

**网关（Admission 层）**
- RPM 限流（按 tenant + path）  
- 单次请求体大小限制（`413`）  
- Public Surface 白名单  

**数据面（Cost/Storage 层）**
- 并发 ingest job 上限  
- tokens 上限（Stage2/Stage3/with_answer）  
- points/nodes 上限  
- `with_answer` 白名单 / scope 限制  

**错误语义**
- 超额：`402`（配额/订阅）  
- 限流：`429`（含 `Retry-After`）  
- 权限不足：`403`  

---

## 10. Memory Server 关键配置（SaaS 必须打开）

配置文件：`MOYAN_AGENT_INFRA/modules/memory/config/memory.config.yaml`

```yaml
memory:
  api:
    auth:
      enabled: true
      header: X-API-Token
      jwt:
        jwks_url: ${MEMORY_API_JWKS_URL}
        audience: ${MEMORY_API_JWT_AUD}
        issuer: ${MEMORY_API_JWT_ISS}
        tenant_claim: tenant_id
      signing:
        required: true
        default_secret: ${MEMORY_API_SIGNING_SECRET}
    limits:
      rate_limit_enabled: true
      max_request_bytes: 10485760
    retrieval:
      with_answer_enabled: false
      with_answer_scope: memory.qa
```

Usage WAL 环境变量（数据面 → 控制面）
- `MEMORY_USAGE_WAL_ENABLED=true`  
- `MEMORY_USAGE_SINK_URL=http://control-plane/internal/usage/events`  
- `MEMORY_USAGE_SINK_INTERNAL_KEY=<internal_key>`（或 `MEMORY_USAGE_SINK_AUTHORIZATION`）  

## 10.1 运行配置最小集（内测）

**网关（Gateway）必须具备的配置**
- Supabase：`SUPABASE_URL`、`SUPABASE_SERVICE_ROLE_KEY`  
- Internal JWT：`INTERNAL_JWT_PRIVATE_KEY`、`INTERNAL_JWT_ISSUER`、`INTERNAL_JWT_AUDIENCE`
  > **注意**：`PRIVATE/PUBLIC KEY` 建议存储为 **Base64 编码的 PEM 字符串**（单行），加载时先解码，避免多行环境变量的 `\n`/`\\n` 混淆。  
  > 示例：`cat private.pem | base64 -w0`  
- 上游地址：
  - 控制面 API（现有）：`GATEWAY_API_BASE_URL`  
  - Memory Service（需新增或等价配置）：`GATEWAY_MEMORY_SERVICE_URL`  
  - Auth（现有）：`GATEWAY_AUTH_BASE_URL` 或 `SUPABASE_AUTH_URL`  
- 白名单：`GATEWAY_PUBLIC_WHITELIST`

**控制面 API（Qbrain API）必须具备的配置**
- 数据库：`SUPABASE_URL`、`SUPABASE_SERVICE_ROLE_KEY`  
- 队列：`REDIS_URL`、`QUEUE_PREFIX`  
- internal JWT 验签：`INTERNAL_JWT_PUBLIC_KEY`、`INTERNAL_JWT_ISSUER`、`INTERNAL_JWT_AUDIENCE`  
- 用量入口鉴权（任选其一）：`INTERNAL_USAGE_KEY` 或 `INTERNAL_USAGE_AUTHORIZATION`

**数据面（Memory Service）必须具备的配置**
- JWT 验签：`MEMORY_API_JWKS_URL`、`MEMORY_API_JWT_ISS`、`MEMORY_API_JWT_AUD`  
- 写入签名（若启用）：`MEMORY_API_SIGNING_SECRET`  
- 用量 WAL：`MEMORY_USAGE_WAL_ENABLED`、`MEMORY_USAGE_SINK_URL`、`MEMORY_USAGE_SINK_INTERNAL_KEY`  
- with_answer：`MEMORY_API_WITH_ANSWER_ENABLED=false`（内测默认关闭）

---

## 11. 组件级施工清单（逐项落地）

### 11.1 控制面（Qbrain API）
- 表：`accounts`、`api_keys`、`plans`、`subscriptions`、`usage_events`、`usage_daily`  
- API：
  - `POST /internal/usage/events`（批量 + 幂等）  
  - `POST /internal/usage/aggregate/daily`  
  - `GET /internal/plans/{plan_id}?version=...`  
- Key 生命周期：明文只展示一次，库中仅存 hash  

### 11.2 网关（Qbrain Gateway）
- 校验 Public API Key：`sha256` → `api_keys.key_hash`  
- scopes 与 plan_id/entitlement_version 注入 JWT  
- JWT `sub=api_key_id`（必须修正）  
- 签发 RS256 + JWKS endpoint  
- 记录 request 事件（推荐队列/WAL）  
- 白名单 Public Surface  
- 透传 `X-Request-ID`（不存在则生成）

### 11.3 数据面（Memory）
- 开启 JWT 验签：`auth.enabled=true`  
- 配置 JWKS / issuer / audience  
- 开启 usage WAL → 控制面 `/internal/usage/events`  
- `with_answer` 默认关闭

### 11.4 SDK
- base_url = Gateway 域名  
- 仅用 `Authorization: Bearer <public_api_key>`  
- 始终携带 `user_tokens[]` 与 `commit_id`

### 11.5 施工蓝图（对齐版，含代码/SQL模板）
> 来源：`MOYAN_AGENT_INFRA/saas对接文档.md`。如有冲突，以本文为准。以下代码/SQL仅用于施工说明。

#### 11.5.1 对接缺口分析（对齐版）
| 模块 | 现状 | 目标收束 |
|---|---|---|
| Gateway | `/v1/memory/*` 路由到 mock_core | Public Surface 才能转发到 Memory |
| Gateway | JWT scopes 固定为旧值 | 内测统一 `test`，签发时展开 `memory.read/write` |
| Control Plane API | 无 `/internal/usage/events` | 必须提供用量入库接口 |
| Control Plane API | 无 plan/entitlement 查询 | 必须提供 `/internal/plans/{plan_id}` |
| Memory Service | 已支持 scope 校验 | 依赖网关补齐 scopes |
| Memory Service | WAL 未必指向控制面 | 必须配置 sink 指向控制面 |

#### 11.5.2 Gateway 路由收敛（代码模板）
**Before（示意）**
```javascript
function resolveTargetBase(pathname) {
  if (pathname.startsWith('/v1/memory')) {
    return MOCK_CORE_BASE_URL;
  }
  if (pathname.startsWith('/auth/v1/')) {
    return AUTH_BASE_URL;
  }
  return API_BASE_URL;
}
```

**After（对齐 Public Surface）**
```javascript
function resolveTargetBase(pathname) {
  if (
    pathname === '/health' ||
    pathname.startsWith('/ingest/') ||
    pathname.startsWith('/retrieval/') ||
    pathname.startsWith('/ingest/jobs/') ||
    pathname.startsWith('/ingest/sessions/')
  ) {
    return MEMORY_SERVICE_URL;
  }
  if (pathname.startsWith('/auth/v1/')) {
    return AUTH_BASE_URL;
  }
  return API_BASE_URL;
}
```

#### 11.5.3 Internal JWT Claims 改造（代码模板）
```javascript
const payload = {
  iss: INTERNAL_JWT_ISSUER,
  aud: INTERNAL_JWT_AUDIENCE,
  sub: apiKeyId,                // 必须是 api_key_id
  tenant_id: accountId,         // account_id = tenant_id
  scopes: ['memory.read', 'memory.write', 'test'],
  plan_id: planId,
  entitlement_version: 1,
  rid: requestId,
  iat: nowSeconds,
  exp: nowSeconds + 300
};
```
> 说明：`test` 是内测标签；数据面依赖 `memory.read/write`。

#### 11.5.4 Usage Sink 接口（模板）
```javascript
server.post('/internal/usage/events', async (request, reply) => {
  const internalKey = request.headers['x-internal-key'];
  if (internalKey !== process.env.INTERNAL_USAGE_KEY) {
    return reply.status(403).send({ code: 'forbidden' });
  }

  const { events } = request.body ?? {};
  // 使用 on_conflict=event_id 做幂等
  await supabaseRequest('/usage_events?on_conflict=event_id', {
    method: 'POST',
    headers: { Prefer: 'resolution=ignore-duplicates' },
    body: JSON.stringify(events || [])
  });

  return reply.send({ accepted: (events || []).length });
});
```

#### 11.5.5 数据库 Schema 模板（对齐版）
> 说明：控制面用 `account_id` 表示租户（= tenant_id）。

```sql
-- plans
CREATE TABLE plans (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  scopes TEXT[] NOT NULL DEFAULT ARRAY['test'],
  entitlement JSONB NOT NULL DEFAULT '{}'::jsonb,
  status TEXT NOT NULL DEFAULT 'active',
  version INT NOT NULL DEFAULT 1,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
  updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- accounts 绑定 plan
ALTER TABLE accounts ADD COLUMN plan_id TEXT DEFAULT 'free';
ALTER TABLE accounts ADD CONSTRAINT accounts_plan_fk FOREIGN KEY (plan_id) REFERENCES plans(id);

-- usage_events
CREATE TABLE usage_events (
  event_id TEXT PRIMARY KEY,
  account_id UUID NOT NULL REFERENCES accounts(id),
  api_key_id UUID REFERENCES api_keys(id),
  event_type TEXT NOT NULL,
  request_id TEXT,
  ts TIMESTAMPTZ NOT NULL,
  metrics JSONB NOT NULL DEFAULT '{}'::jsonb,
  created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX usage_events_account_ts_idx ON usage_events(account_id, ts);

-- usage_daily (按 tenant 汇总)
CREATE TABLE usage_daily (
  account_id UUID NOT NULL REFERENCES accounts(id),
  day DATE NOT NULL,
  request_count BIGINT NOT NULL DEFAULT 0,
  llm_total_tokens BIGINT NOT NULL DEFAULT 0,
  graph_nodes_written BIGINT NOT NULL DEFAULT 0,
  vector_points_written BIGINT NOT NULL DEFAULT 0,
  PRIMARY KEY (account_id, day)
);
```

#### 11.5.6 分阶段落地（Phase 1-3）
| Phase | 目标 | 对齐点 | 通过标准 |
|---|---|---|---|
| Phase 1 | 最小闭环：SDK→Gateway→Memory | Public Surface + JWT | ingest/retrieval 可跑通 |
| Phase 2 | 计量闭环 | Usage events/WAL | request/llm/write 入库 |
| Phase 3 | 配额/限流 | Entitlement/限制 | 429/402 行为可验证 |
说明：Phase 的“通过标准”以第 12 章验收清单与细则为准。

---

## 12. 端到端验收（E2E Checklist）

### 12.1 验收清单（目的与对齐点）

| 验收项 | 达成目的 | 对齐的设计点 | 通过标准 |
|---|---|---|---|
| 控制面创建 tenant + api_key | 建立租户边界与对外凭证 | 责任矩阵/ID 对齐 | 能在控制台看到 tenant 与 key |
| 网关签发 internal JWT | 保证数据面只信任网关 | JWT Claims 规范 | JWT 含 `tenant_id` + `sub=api_key_id` |
| scope 统一为 `test` | 内测阶段简化权限模型 | 统一 Scope 策略 | JWT scopes 展开为 `memory.read/write` |
| SDK ingest 成功 | 打通写入链路 | Public Surface 冻结 | 返回 `job_id` 且 HTTP 200 |
| ingest job 状态可完成 | 验证异步管线 | 任务状态机 | 状态进入 `COMPLETED` |
| SDK retrieval 返回证据 | 打通检索链路 | 数据面检索能力 | `evidence_details` 非空 |
| with_answer 关闭 | 成本/风险控制 | with_answer 策略 | 请求中强制 `with_answer=false` |
| usage_events 入库 | 计量闭环 | request/llm/write 计量 | 三类事件均可查 |
| 用量按 tenant 汇总 | 当前内测策略收敛 | 计量维度定义 | usage_daily 只按 tenant 聚合 |

### 12.1.1 通过标准细则（硬门槛）
说明：任一条未满足即视为未通过；通过标准是联调放行的硬门槛。

- **控制面创建 tenant + api_key**：控制面返回 `tenant_id`/`api_key_id`/`public_api_key` 三者齐全；`api_key` 状态为 `active`；`public_api_key` 可通过网关鉴权（非 401）；`api_key_id` 可反查到对应 `tenant_id`。  
- **网关签发 internal JWT**：JWT 采用 RS256 且能被 JWKS 验签；包含 `tenant_id`、`sub=api_key_id`、`scopes`；`exp-iat<=300s`。  
- **scope 统一为 `test`**：外部只出现 `test`；internal JWT 必含 `memory.read`/`memory.write`（可附带 `test`）；缺少任一 scope 时必须被拒绝。  
- **SDK ingest 成功**：HTTP 200 且响应包含非空 `job_id`；同 `(tenant_id, session_id, commit_id)` 重放返回同一 `job_id`（幂等）。  
- **ingest job 状态可完成**：查询 `job_id` 最终 `status=COMPLETED` 且 `last_error` 为空；`FAILED` 视为未通过。  
- **SDK retrieval 返回证据**：HTTP 200 且 `evidence_details` 数组非空（针对已完成 ingest 的数据）。  
- **with_answer 关闭**：SDK 请求 `with_answer=true` 时网关必须拒绝或改写为 `false`（仅 benchmark 白名单可放行）；转发给 Memory 的请求体中 `with_answer=false`。  
- **usage_events 入库**：同一 `request_id` 至少出现 `request` 事件；发生 LLM/写入时对应 `llm`/`write` 事件存在；重复事件写入不新增记录（幂等）。  
- **用量按 tenant 汇总**：`usage_daily` 每日仅按 `account_id(tenant)` 聚合；总计与当日 `usage_events` 求和一致；不生成 `api_key_id` 维度聚合。  

### 12.2 E2E 最小流程

1) **控制面创建 tenant + api_key**  
2) **SDK ingest** → 返回 `job_id`  
3) **SDK poll job** → `COMPLETED`  
4) **SDK retrieval** → 返回 evidences  
5) **控制面 usage_events**  
   - request/llm/write 三类事件均入库  

**最小 curl 示例**
```bash
# 1) ingest
curl -sS -X POST "http://<gateway>/ingest/dialog/v1" \
  -H "Authorization: Bearer <public_api_key>" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: req_123" \
  -d '{"session_id":"s1","user_tokens":["user:1"],"turns":[{"role":"user","text":"hi"}],"commit_id":"c1"}'

# 2) job status
curl -sS "http://<gateway>/ingest/jobs/<job_id>" \
  -H "Authorization: Bearer <public_api_key>"

# 3) retrieval
curl -sS -X POST "http://<gateway>/retrieval/dialog/v2" \
  -H "Authorization: Bearer <public_api_key>" \
  -H "Content-Type: application/json" \
  -d '{"query":"hi","user_tokens":["user:1"],"topk":5}'
```

---

## 13. 常见问题排查

- `401 tenant_claim_missing`：JWT 中缺 `tenant_id` 或 `tenant_claim` 配置不一致。  
- `403 insufficient_scope`：JWT scopes 未包含 `memory.read/write`。  
- `401 signature_required`：数据面开启签名但网关未注入 `X-Signature`。  
- `usage_events 无数据`：Memory 未开启 WAL 或控制面 `/internal/usage/events` 不可达。  
- `retrieval 无结果`：`user_tokens` 不匹配或 session 未完成 ingest（job 未完成）。

---

## 14. 版本兼容性与演进策略

- 本文档适用于 API Version 2.x（如 `/retrieval/dialog/v2`）。  
- 新版本发布需保留至少一个大版本的向后兼容期。  
- 进入弃用期的版本需提前公告，给 SDK/业务方留出迁移窗口。  

---

## 15. 风险与回滚策略

| 阶段 | 风险 | 回滚方式 |
|---|---|---|
| **Phase 1** | JWT 密钥不匹配 / 验签失败 | 恢复 Gateway 路由指向 `MOCK_CORE` |
| **Phase 2** | Usage Sink 不通 / WAL 堆积 | 设置数据面 `MEMORY_USAGE_WAL_ENABLED=false` |
| **Phase 3** | 限流误触发 / 影响正常业务 | Gateway 开启 Bypass 模式（跳过限流逻辑） |

---

## 16. 代码落点索引（快速定位）

**控制面 / 网关**
- `Sealos_Saas/Qbrain_Saas/apps/gateway/src/index.js`  
- `Sealos_Saas/Qbrain_Saas/apps/api/src/index.js`  
- `Sealos_Saas/Qbrain_Saas/apps/worker/src/index.js`  
- `Sealos_Saas/Qbrain_Saas/supabase/migrations/20251224145146_init_schema.sql`  

**数据面 / SDK**
- `MOYAN_AGENT_INFRA/modules/memory/api/server.py`  
- `MOYAN_AGENT_INFRA/modules/memory/infra/usage_wal.py`  
- `MOYAN_AGENT_INFRA/modules/memory/config/memory.config.yaml`  
- `MOYAN_AGENT_INFRA/SDK使用说明.md`  
- `MOYAN_AGENT_INFRA/开发者API 说明文档.md`  
