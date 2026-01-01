# SaaS 对接施工手册（对齐版）

> 说明：本文为**施工手册（How）**，所有规范与契约以 `MOYAN_AGENT_INFRA/SaaS_Integration_Guide.md` 为唯一真理（What）。  
> 目标：任何工程师按本文可直接落地 SDK → SaaS Gateway → Memory Service 的联调闭环。

---

# 第一部分：系统现状与角色划分

## 1. 三方系统概览

| 系统 | 仓库位置 | 技术栈 | 当前状态 |
| :-- | :-- | :-- | :-- |
| **omem SDK** | `MOYAN_AGENT_INFRA/` | Python | ✅ 基本完善 |
| **Memory Service（数据面）** | `MOYAN_AGENT_INFRA/modules/memory/` | Python (FastAPI) | ✅ 基本完善 |
| **SaaS 控制面 (Qbrain_Saas)** | `Sealos_Saas/Qbrain_Saas/` | Node.js (Fastify + Supabase) | 🚧 需对接 |

## 2. 术语与 ID 对齐（必须统一）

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

**警告**：当前 Qbrain Gateway 的 JWT `sub` 默认是 account_id（错误），必须调整为 `api_key_id`，否则 BYOK/usage 会错账。

## 3. 系统拓扑与信任边界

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

## 4. 内测收束策略（当前）

- **统一外部 scope 名称为 `test`**（对外语义：含 read + write）。  
- **internal JWT 必须展开为** `scopes: ["memory.read", "memory.write"]`（可附带 `test` 标签）。  
- **with_answer 默认必须为 `false`**，仅 benchmark/评测白名单允许为 `true`。  
- **commit_id 必填**，为空或缺失返回 `400 commit_id_required`。  
- **用量聚合仅按 tenant**，不区分 `api_key_id` / `user_tokens`。

## 5. 责任矩阵（严格职责分离）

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
- `usage_daily` 聚合

**Memory Service**
- JWT 验签 + scope 二次校验  
- 执行写入/检索/抽取  
- 记录 llm/write usage 事件（WAL + flush）  
- 可选写入签名校验（HMAC）

## 6. Public Surface 与 Scope 映射（对外只开最小集）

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

**数据面 scope 内置映射**
- `memory.write`: `/ingest/dialog/v1`  
- `memory.read`: `/retrieval/dialog/v2`, `/ingest/jobs/*`, `/ingest/sessions/*`

---

# 第二部分：当前对接缺口分析

## 7. 已对齐能力（可直接使用）

| 能力 | SDK | 网关 (Qbrain) | 数据面 (Memory) |
| :-- | :-- | :-- | :-- |
| Bearer Token 认证 | ✅ | ✅ 从 Authorization 提取 | ✅ 从 X-API-Token 解析 |
| X-Request-ID 贯穿 | ✅ 可自带 | ✅ 生成并透传 | ✅ 读取并记录 |
| Internal JWT 签发 | - | ✅ RS256 签名 | ✅ 验签解析 |
| API Key 管理 | - | ✅ CRUD + revoke | - |

## 8. 关键缺口（必须补齐，按规范对齐）

### 8.1 网关侧缺口（Qbrain Gateway）

| 缺口 | 现状 | 需要做 |
| :-- | :-- | :-- |
| **路由到 Memory Service** | `/v1/memory/*` 路由到 `mock_core` | 改为 Public Surface 白名单 → Memory Service |
| **Request 用量落库** | 只做代理，未记录 request 事件 | 每个请求写入 `usage_events` |
| **RPM 限流** | 未实现 | 按 tenant + path 进行 RPM 限流 |
| **请求体大小限制** | 未实现 | 拒绝超过 `max_request_bytes` 的请求 (413) |
| **Scope 映射** | 固定返回 `test_user` | 外部统一 `test`，internal JWT 展开 `memory.read/write` |
| **Internal JWT Claims 补齐** | 缺 `tenant_id/plan_id/entitlement_version` | 从 DB 查询并注入 |
| **错误响应体统一** | 不同服务格式不一致 | 网关统一错误响应体结构 |

### 8.2 控制面 API 侧缺口（Qbrain API）

| 缺口 | 现状 | 需要做 |
| :-- | :-- | :-- |
| **Usage Sink 接口** | 仅读取，无写入接口 | 新增 `POST /internal/usage/events` |
| **Plan/Entitlement 管理** | 无 | 新增 `plans` 表与 `GET /internal/plans/{plan_id}` |
| **Usage 聚合** | 无标准聚合 | 新增 `usage_daily` 聚合与调度 |
| **统一错误响应** | 无 | 与网关保持统一错误体 |

### 8.3 数据面侧缺口（Memory Service）

| 缺口 | 现状 | 需要做 |
| :-- | :-- | :-- |
| **Scope 执行** | 只解析 tenant，未校验 scopes | 读取 JWT scopes 并按端点校验 |
| **Entitlement 缓存** | 无 | 实现 plan_id + version 缓存 + 控制面拉取 |
| **Usage WAL Sink 配置** | 环境变量已定义，未连真实控制面 | 配置 `MEMORY_USAGE_SINK_URL` 指向控制面 |
| **with_answer 约束** | 缺 | 默认强制 false（除 benchmark 白名单） |

---

# 第三部分：网关路由改造方案

## 9. 将 mock_core 替换为 Memory Service

### 9.1 当前路由逻辑（`gateway/src/index.js`）

```javascript
function resolveTargetBase(pathname) {
  if (pathname.startsWith('/v1/memory')) {
    return MOCK_CORE_BASE_URL;  // 🔴 当前：mock_core
  }
  if (pathname.startsWith('/auth/v1/')) {
    return AUTH_BASE_URL;
  }
  return API_BASE_URL;
}
```

### 9.2 目标路由逻辑（Public Surface 白名单）

```javascript
function resolveTargetBase(pathname) {
  // Memory Service 路由（仅 Public Surface）
  if (
    pathname === '/health' ||
    pathname.startsWith('/ingest/dialog/v1') ||
    pathname.startsWith('/ingest/jobs/') ||
    pathname.startsWith('/ingest/sessions/') ||
    pathname.startsWith('/retrieval/dialog/v2')
  ) {
    return MEMORY_SERVICE_URL;  // 🟢 真实 Memory Service
  }

  if (pathname.startsWith('/auth/v1/')) {
    return AUTH_BASE_URL;
  }

  return API_BASE_URL;
}
```

### 9.3 新增环境变量

```yaml
GATEWAY_MEMORY_SERVICE_URL: http://memory:8000  # Memory Service 内网地址
```

> 说明：若开启 HMAC 签名，还需 `MEMORY_API_SIGNING_SECRET`。

---

# 第四部分：Internal JWT 改造方案

## 10. JWT Claims 对齐

### 10.1 目标 JWT Claims（符合规范）

```javascript
const payload = {
  iss: 'moyan-gateway',
  aud: 'moyan-data',
  sub: apiKeyId,                // ✅ 必须是 api_key_id
  tenant_id: tenantId,          // ✅ 必须存在
  scopes: ['memory.read', 'memory.write', 'test'],
  plan_id: planId,
  entitlement_version: 1,
  iat: nowSeconds,
  exp: nowSeconds + 300,        // exp-iat <= 300s
};
```

### 10.2 Gateway 查询逻辑（获取 plan/scopes）

```javascript
async function fetchApiKeyRecord(plaintextKey) {
  const hash = hashApiKey(plaintextKey);

  // 关联查询 accounts → plans
  const result = await supabaseRequest(
    `/api_keys?key_hash=eq.${hash}&revoked_at=is.null&deleted_at=is.null` +
    `&select=id,account_id,accounts(plan_id,plans(scopes,entitlement_version))`
  );

  return result?.[0] ?? null;
}
```

### 10.3 Header 注入（网关 → 数据面）

- `X-API-Token: <internal_jwt>`  
- `X-Request-ID: <uuid>`  
- `X-Tenant-ID: <tenant_id>`（覆盖外部传入）  
- `X-Principal-ApiKey-Id: <api_key_id>`（可选）

**禁止透传**：外部 `Authorization`、`X-API-Key`。

### 10.4 可选：写入签名（HMAC）

当数据面 `auth.signing.required=true` 时，网关必须注入签名：

```javascript
const crypto = require('crypto');

function signRequest(requestPath, rawBodyBuffer, ts) {
  const secret = process.env.MEMORY_API_SIGNING_SECRET;
  // 注意：必须只使用 path（不含 query），并使用原始 body bytes
  const payload = `${ts}.${requestPath}.` + (rawBodyBuffer.length ? rawBodyBuffer.toString('utf8') : '');
  return crypto.createHmac('sha256', secret).update(payload).digest('hex');
}

const ts = Math.floor(Date.now() / 1000).toString();
const requestPath = new URL(req.url, 'http://internal').pathname; // 仅 path，不包含 query
const signature = signRequest(requestPath, req.rawBody, ts);
proxyReq.setHeader('X-Signature-Ts', ts);
proxyReq.setHeader('X-Signature', signature);
```

### 10.5 Scope 二次校验（必须）

- 网关先校验 scope（快拒绝）。  
- 数据面再次校验 scope（防漏网）。  
- **注意**：Memory 对“无 scopes 的 token”默认放行（legacy），网关必须保证 scopes 非空。

---

# 第五部分：请求契约收束（SDK ↔ SaaS ↔ Service）

## 11. 请求头规范

### 11.1 SDK → SaaS（外网）
- `Authorization: Bearer <public_api_key>`（必须）  
- `Content-Type: application/json`（POST 必须）  
- `X-Request-ID: <uuid>`（建议；若缺失网关生成）  
- `X-Tenant-ID`（可带但不可信，网关必须忽略）

### 11.2 SaaS → Service（内网）
- `X-API-Token: <internal_jwt>`（必须）  
- `X-Request-ID: <uuid>`（必须）  
- `X-Tenant-ID: <tenant_id>`（必须）  
- `X-Principal-ApiKey-Id: <api_key_id>`（可选）

> 说明：请求体默认透传，仅在网关侧强制 `with_answer=false` 与 `commit_id` 校验。

## 12. `/ingest/dialog/v1`

### 12.1 最小体（SDK → SaaS）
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

### 12.2 完整体 + 默认值 + 校验规则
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

## 13. `/retrieval/dialog/v2`

### 13.1 最小体（SDK → SaaS）
```json
{
  "query": "他喜欢什么？",
  "user_tokens": ["user:42"],
  "topk": 30,
  "with_answer": false
}
```

### 13.2 完整体 + 默认值 + 校验规则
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

## 14. Job / Session 响应结构

### 14.1 `/ingest/jobs/{job_id}` 响应结构（完整体）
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

### 14.2 `/ingest/sessions/{session_id}` 响应结构（完整体）
```json
{
  "session_id": "sess_001",
  "latest_job_id": "job_abc123",
  "latest_status": "COMPLETED",
  "cursor_committed": "t0007",
  "time_quality_summary": "trusted"
}
```

## 15. 校验规则、错误与重试

### 15.1 SaaS 校验规则（内测收束）
- `Authorization` 必须存在（缺失即 401）。  
- `user_tokens` 必须存在且非空。  
- `commit_id` 必须存在且非空；为空或缺失返回 `400 commit_id_required`。  
- `with_answer` 必须为 `false`（仅 benchmark 允许 true）。  
- `Content-Length` 超过上限直接 413（网关执行）。  

### 15.2 错误码与重试
| 状态码 | 语义 | SDK 行为 |
|---|---|---|
| 400 | invalid_request / commit_id_required | 立即失败 |
| 401 | missing/invalid api key | 立即失败 |
| 403 | insufficient scope / with_answer_forbidden | 立即失败 |
| 429 | rate limit | **重试**（遵循 `Retry-After`） |
| 413 | request too large | 立即失败 |
| 402 | quota/subscription exceeded | 立即失败 |
| 503/504 | 下游不可用/超时 | **重试** |

### 15.3 统一错误响应体（Gateway & Memory）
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
- `error.code`：固定枚举（建议大写 snake case）。  
- `error.message`：可读文本。  
- `error.request_id`：与 `X-Request-ID` 一致（若缺失由网关生成）。

### 15.4 错误归因与责任归属
- 401/invalid key：由网关产生（API Key 校验失败）。  
- 403/insufficient scope：优先由网关产生；若网关放行但数据面校验失败，检查 internal JWT scopes。  
- 429：由网关限流产生（数据面不应对外直接限流）。  
- 503/504：网关转发异常或数据面高成本超时（需结合日志定位）。

---

# 第六部分：控制面内部 API 与用量计量

## 16. 控制面内部 API（必须实现）

### 16.1 拉取 Entitlement
`GET /internal/plans/{plan_id}?version={entitlement_version}`  
- 返回 `Entitlement` JSON。  
- 数据面缓存 `(plan_id, entitlement_version)`，TTL≈300s。  
- 控制面不可达 → 数据面返回 `503`（宁可拒绝也不要放行无限制）。

### 16.2 用量事件写入
`POST /internal/usage/events`  
- 仅内网可达；支持 `X-Internal-Key` 或 `Authorization`。  
- 幂等：`usage_events.event_id` 全局唯一（`INSERT ... ON CONFLICT DO NOTHING`）。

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

**示例实现（Fastify）**
```javascript
server.post('/internal/usage/events', async (request, reply) => {
  const requestId = request.headers['x-request-id'] || null;
  const authHeader = request.headers['authorization'];
  const internalKey = request.headers['x-internal-key'];

  if (!authHeader && !internalKey) {
    return reply.status(403).send({
      error: { code: 'FORBIDDEN', message: 'Missing internal auth', request_id: requestId }
    });
  }

  const { events } = request.body ?? {};
  await supabaseRequest('/usage_events?on_conflict=event_id', {
    method: 'POST',
    headers: { Prefer: 'resolution=ignore-duplicates,return=representation' },
    body: JSON.stringify(events || [])
  });

  return reply.send({ accepted: (events || []).length });
});
```

### 16.3 Usage 聚合
`POST /internal/usage/aggregate/daily`  
- 触发 `usage_daily` 聚合（建议由 cron/worker 调度）。  
- 聚合维度：tenant/day。

## 17. 用量事件结构与幂等

### 17.1 事件结构（统一 envelope）
- `event_id`：幂等主键  
- `event_type`：`request` / `llm` / `write`  
- `tenant_id`, `api_key_id`, `request_id`  
- `timestamp`（ISO8601）  
- `metrics`（事件详情）

### 17.2 event_id 生成规则（推荐）
| event_type | 建议 event_id |
|---|---|
| request | `hash(tenant_id + api_key_id + request_id)` |
| llm | `hash(tenant_id + api_key_id + (job_id or request_id) + stage + call_index)` |
| write | `hash(tenant_id + job_id + write)` |

**注意**：当前 Memory `write` 事件未显式提供 deterministic `event_id`（WAL 可能生成随机 id）。如需强幂等，请补齐 deterministic id。

### 17.3 各事件示例（对齐控制面入库字段）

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

### 17.3 计量维度（内测）
- 仅按 `tenant_id` 汇总用量（不区分 `api_key_id` / `user_tokens`）。  
- request/llm/write 事件仍可带 `api_key_id`，但控制台与报表阶段不使用。  
- `usage_daily` 以 tenant/day 为唯一聚合维度。

---

# 第七部分：数据库 Schema 补齐

## 18. Qbrain Supabase 需新增的表

### 18.1 plans（套餐定义）
```sql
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
```

### 18.2 accounts 表增加 plan_id
```sql
ALTER TABLE accounts ADD COLUMN plan_id TEXT DEFAULT 'free';
ALTER TABLE accounts ADD CONSTRAINT accounts_plan_fk FOREIGN KEY (plan_id) REFERENCES plans(id);
```

### 18.3 usage_events（用量事件）
```sql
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
```

### 18.4 usage_daily（按 tenant 汇总）
```sql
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

---

# 第八部分：施工步骤（Phase 分解）

## 19. Phase 1：最小闭环

### 19.1 目标
**SDK 发请求 → Gateway 验权转发 → Memory Service 执行 → 返回结果**

### 19.2 施工清单
| # | 任务 | 负责侧 | 验收标准 |
| :-- | :-- | :-- | :-- |
| 1.1 | 新增 `GATEWAY_MEMORY_SERVICE_URL` | Gateway | 配置生效 |
| 1.2 | 路由改造为 Public Surface 白名单 | Gateway | ingest/retrieval/jobs/sessions 可达 |
| 1.3 | 补齐 JWT Claims（tenant_id/plan_id/scopes） | Gateway | JWT 必含所有必需字段 |
| 1.4 | Memory 配置 JWKS 验签 | 数据面 | 能解析网关签发 JWT |
| 1.5 | 网关注入 HMAC（若 signing.required=true） | Gateway | 签名校验通过 |
| 1.6 | 数据面 scope 二次校验 | 数据面 | 无 write scope 时 403 |
| 1.7 | 端到端冒烟测试 | 全链路 | ingest 返回 job_id，retrieval 有结果 |

### 19.3 验收脚本（最小）
```bash
# 1) 通过控制面创建 API Key（示例，按真实控制面替换）
API_KEY=$(curl -sS http://localhost:4000/apikeys -H "Content-Type: application/json" -d '{"label":"test"}' | jq -r '.api_key_plaintext')

# 2) ingest
JOB_ID=$(curl -sS -X POST "http://localhost:4100/ingest/dialog/v1" \
  -H "Authorization: Bearer $API_KEY" \
  -H "Content-Type: application/json" \
  -H "X-Request-ID: req_123" \
  -d '{"session_id":"sess-001","user_tokens":["user:42"],"turns":[{"turn_id":"t1","role":"user","text":"你好"}],"commit_id":"commit-001"}' | jq -r '.job_id')

# 3) poll job（直到 COMPLETED）
curl -sS "http://localhost:4100/ingest/jobs/$JOB_ID" \
  -H "Authorization: Bearer $API_KEY"

# 4) retrieval
curl -sS -X POST "http://localhost:4100/retrieval/dialog/v2" \
  -H "Authorization: Bearer $API_KEY" \
  -H "Content-Type: application/json" \
  -d '{"user_tokens":["user:42"],"query":"你好","topk":5,"with_answer":false}'
```

## 20. Phase 2：用量计量闭环

### 20.1 目标
**request/llm/write 事件全部落库，控制台可看用量**

### 20.2 施工清单
| # | 任务 | 负责侧 | 验收标准 |
| :-- | :-- | :-- | :-- |
| 2.1 | 新增 `POST /internal/usage/events` | 控制面 API | 接口可调通 |
| 2.2 | 新增 `usage_events`/`usage_daily` 表 | 控制面 DB | 迁移执行成功 |
| 2.3 | 新增 `plans` 表与默认 plan | 控制面 DB | 迁移执行成功 |
| 2.4 | 数据面配置 WAL + Sink | 数据面 | usage_events 可入库 |
| 2.5 | 网关记录 request 事件 | Gateway | 每个请求写入 usage_events |
| 2.6 | 用量对账验证 | 全链路 | request/llm/write 三类事件可查 |

## 21. Phase 3：配额与限流

### 21.1 目标
**超额返回 429/402，配额执行可验证**

### 21.2 施工清单
| # | 任务 | 负责侧 | 验收标准 |
| :-- | :-- | :-- | :-- |
| 3.1 | 实现 per-tenant RPM 限流 | Gateway | 超限返回 429 + Retry-After |
| 3.2 | 实现 max_request_bytes 拦截 | Gateway | 超限返回 413 |
| 3.3 | 新增 `GET /internal/plans/{plan_id}` | 控制面 API | 数据面可拉取 |
| 3.4 | 数据面实现 Entitlement 缓存 | 数据面 | 缓存命中率可观测 |
| 3.5 | 数据面实现 tokens/points 配额检查 | 数据面 | 超额返回 402 |
| 3.6 | 配额压测验证 | 全链路 | Free 套餐超限被拒 |

---

# 第九部分：端到端验收（E2E Checklist）

> 说明：本节是“最终放行标准”。任一条未满足即视为未通过。

## 22. 验收清单（目的与对齐点）

| 验收项 | 达成目的 | 对齐的设计点 | 通过标准 |
|---|---|---|---|
| 控制面创建 tenant + api_key | 建立租户边界与对外凭证 | 责任矩阵/ID 对齐 | 返回 `tenant_id`/`api_key_id`/`public_api_key` 且 key 为 active |
| 网关签发 internal JWT | 数据面只信任网关 | JWT Claims 规范 | JWT 含 `tenant_id` + `sub=api_key_id` + `scopes` 且 `exp-iat<=300s` |
| scope 统一为 `test` | 内测简化权限模型 | 统一 Scope 策略 | 外部只出现 `test`；internal JWT 必含 `memory.read/write`（可附加 `test`） |
| SDK ingest 成功 | 打通写入链路 | Public Surface 冻结 | HTTP 200 + 响应含非空 `job_id`；重放幂等 |
| ingest job 状态可完成 | 验证异步管线 | 任务状态机 | `status=COMPLETED` 且 `last_error` 为空 |
| SDK retrieval 返回证据 | 打通检索链路 | 检索能力 | `evidence_details` 非空（针对已完成 ingest 数据） |
| with_answer 关闭 | 成本/风险控制 | with_answer 策略 | SDK `with_answer=true` 被拒绝或改写为 false；转发体为 false |
| usage_events 入库 | 计量闭环 | request/llm/write 计量 | 三类事件可查；重复 event 不新增（幂等） |
| 用量按 tenant 汇总 | 内测计量收敛 | 计量维度定义 | `usage_daily` 仅按 tenant/day 聚合且可对账 |

## 23. E2E 最小流程（建议执行顺序）

1) 控制面创建 `tenant` + `api_key`（拿到 `public_api_key`）  
2) SDK 调用 `POST /ingest/dialog/v1`（拿到 `job_id`）  
3) SDK poll：`GET /ingest/jobs/{job_id}` 直到 `COMPLETED`  
4) SDK 调用 `POST /retrieval/dialog/v2`（返回 evidences）  
5) 控制面核查 `usage_events`（request/llm/write）与 `usage_daily` 聚合  

> 提示：本节验收脚本与期望结果细则以 `MOYAN_AGENT_INFRA/SaaS_Integration_Guide.md` 为准。

---

# 第十部分：环境变量汇总

## 24. 各服务环境变量对齐表

### 24.1 Gateway
```bash
# 必须
GATEWAY_MEMORY_SERVICE_URL=http://memory:8000
GATEWAY_API_BASE_URL=http://api:4000
# 二选一（按现网实现）
GATEWAY_AUTH_BASE_URL=http://auth:9999
# 或
SUPABASE_AUTH_URL=http://supabase-auth:9999
SUPABASE_URL=...
SUPABASE_SERVICE_ROLE_KEY=...
INTERNAL_JWT_PRIVATE_KEY=<Base64 PEM 单行>
INTERNAL_JWT_ISSUER=moyan-gateway
INTERNAL_JWT_AUDIENCE=moyan-data
GATEWAY_PUBLIC_WHITELIST=/ingest,/retrieval,/ingest/jobs,/ingest/sessions,/health

# 可选（启用签名时）
MEMORY_API_SIGNING_SECRET=<random_hex>
```
> `PRIVATE/PUBLIC KEY` 建议存储为 Base64 编码的 PEM 字符串（单行），加载时先解码，避免多行环境变量换行问题。示例：`cat private.pem | base64 -w0`

### 24.2 Control Plane API
```bash
# 必须
SUPABASE_URL=...
SUPABASE_SERVICE_ROLE_KEY=...
REDIS_URL=redis://redis:6379
QUEUE_PREFIX=um
INTERNAL_JWT_PUBLIC_KEY=<Base64 PEM 单行>
INTERNAL_JWT_ISSUER=moyan-gateway
INTERNAL_JWT_AUDIENCE=moyan-data

# 用量入口鉴权（二选一）
INTERNAL_USAGE_KEY=<internal_key>
# 或
INTERNAL_USAGE_AUTHORIZATION=Bearer <internal_token>
```

### 24.3 Memory Service
```bash
# JWT 验签
MEMORY_API_JWKS_URL=http://gateway:4100/.well-known/jwks.json
MEMORY_API_JWT_ISS=moyan-gateway
MEMORY_API_JWT_AUD=moyan-data

# with_answer（内测默认关闭）
MEMORY_API_WITH_ANSWER_ENABLED=false

# 签名校验（若开启）
MEMORY_API_SIGNING_SECRET=<same_random_hex_as_gateway>

# Usage WAL
MEMORY_USAGE_WAL_ENABLED=true
MEMORY_USAGE_SINK_URL=http://api:4000/internal/usage/events
MEMORY_USAGE_SINK_INTERNAL_KEY=<internal_key>
# 或
MEMORY_USAGE_SINK_AUTHORIZATION=Bearer <internal_token>
MEMORY_USAGE_WAL_PATH=/data/usage_wal.db

# 存储后端
QDRANT_URL=http://qdrant:6333
NEO4J_URI=bolt://neo4j:7687
```

### 24.4 Memory Server 关键配置（必须打开）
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

---

# 第十一部分：常见问题排查

- `401 tenant_claim_missing`：JWT 中缺 `tenant_id` 或 tenant_claim 配置不一致。  
- `403 insufficient_scope`：JWT scopes 未包含 `memory.read/write`。  
- `401 signature_required`：数据面开启签名但网关未注入 `X-Signature`。  
- `usage_events 无数据`：Memory 未开启 WAL 或控制面 `/internal/usage/events` 不可达。  
- `retrieval 无结果`：`user_tokens` 不匹配或 session 未完成 ingest（job 未完成）。  

---

# 第十二部分：版本兼容性与演进策略

- 本文档适用于 API Version 2.x（如 `/retrieval/dialog/v2`）。  
- 新版本发布需保留至少一个大版本的向后兼容期。  
- 进入弃用期的版本需提前公告，给 SDK/业务方留出迁移窗口。

---

# 第十三部分：风险与回滚策略

## 25. 关键风险

| 风险 | 影响 | 缓解措施 |
| :-- | :-- | :-- |
| JWT 密钥不匹配 | 全部请求 401/403 | 部署前用 curl 验证 JWT 签发/验签 |
| Usage Sink 不通 | WAL 堆积 | 监控 WAL pending 数，告警阈值 100 |
| RPM 计算错误 | 误拦或漏拦 | 先 best_effort 模式（只记录不阻断） |
| Supabase 连接失败 | 网关无法查 Key | 网关启动时检查连接，失败 exit(1) |

## 26. 回滚策略

| 阶段 | 回滚方式 |
| :-- | :-- |
| Phase 1 路由改造 | 恢复 `MOCK_CORE_BASE_URL` 路由 |
| Phase 2 用量落库 | 关闭 `MEMORY_USAGE_WAL_ENABLED` |
| Phase 3 配额限流 | 网关 bypass，数据面 fallback 到无限额 |

---

# 第十四部分：附录——文件改动清单

## 27. Gateway (`Sealos_Saas/Qbrain_Saas/apps/gateway/src/index.js`)

| 改动点 | 说明 |
| :-- | :-- |
| `resolveTargetBase()` | Public Surface 路由白名单 |
| `signJwt(payload)` | Claims 补齐 `tenant_id/plan_id/scopes/entitlement_version` |
| `fetchApiKeyRecord()` | 关联查询 accounts + plans |
| `/.well-known/jwks.json` | 如数据面需要 JWKS |

## 28. Control Plane API (`Sealos_Saas/Qbrain_Saas/apps/api/src/index.js`)

| 改动点 | 说明 |
| :-- | :-- |
| `POST /internal/usage/events` | Usage Sink 接口 |
| `GET /internal/plans/{plan_id}` | Entitlement 查询接口 |
| `POST /internal/usage/aggregate/daily` | 用量聚合入口 |

## 29. Database Migrations (`Sealos_Saas/Qbrain_Saas/supabase/migrations/`)

| 文件 | 说明 |
| :-- | :-- |
| `xxx_create_plans.sql` | 创建 plans 表 |
| `xxx_alter_accounts_add_plan.sql` | accounts 增加 plan_id |
| `xxx_create_usage_events.sql` | 创建 usage_events 表 |
| `xxx_create_usage_daily.sql` | 创建 usage_daily 表 |

## 30. Memory Service（最小改动）

| 改动点 | 说明 |
| :-- | :-- |
| 配置 JWKS/公钥验签 | 改环境变量即可，代码已支持 |
| 配置 Usage WAL Sink | 改环境变量即可，代码已支持 |
| Scope 二次校验 | 在 handler 入口检查 `scopes` claim |
| with_answer 默认关闭 | 配置 `with_answer_enabled=false` |
