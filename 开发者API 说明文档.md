# MOYAN Memory 开发者 API 说明（HTTP）

> **Base URL**：`http://<host>:8000`  
> **协议**：HTTP/1.1 REST（JSON）  
> **Content-Type**：`application/json`  
> **租户隔离**：`auth.enabled=false`（开发/实验默认）时，所有请求必须携带 `X-Tenant-ID`；`auth.enabled=true` 时租户从 Token/JWT 解析，但仍建议同时带上 `X-Tenant-ID` 便于排障与显式对齐。

本文件面向“要接入 MOYAN Memory 的开发者”。目标不是讲架构故事，而是给你一份**可跑通、可对齐、可排障**的接口契约与使用规范。

适用范围说明：
- **SDK 集成**请优先查看 `SDK使用说明.md`（SDK 的调用时机/错误处理/最佳实践都在那里）。
- **ADK 语义工具层（Layer 1）**请查看 `ADK开发者说明文档.md`（`create_memory_runtime`、工具 schema 导出、Agent 工具编排约定）。
- 本文只覆盖**对外 HTTP 契约**；内部施工/过程文档不对外暴露。
- 本文会明确**公开端点**与**内部/诊断端点**边界，避免误用。

内部资料（非必读，仅用于工程维护/回溯设计）：
- `docs/时空知识记忆系统构建理论/8. Python SDK 、api 、mcp设计/HTTP端口现状与SDK对接规划_v0.md`

---

## 目录

1. [概览](#1-概览)
2. [鉴权与安全](#2-鉴权与安全)
3. [快速开始（最小闭环）](#3-快速开始最小闭环)
4. [核心概念与数据契约](#4-核心概念与数据契约)
5. [API 参考（HTTP）](#5-api-参考http)
6. [错误码与重试](#6-错误码与重试)
7. [限制与性能](#7-限制与性能)
8. [兼容性与版本治理](#8-兼容性与版本治理)
9. [最佳实践：对话接入（Session Write）](#9-最佳实践对话接入session-write)

---

## 1. 概览

### 1.1 服务定位（你到底在调用什么）

MOYAN Memory 是一个“**可检索的记忆服务**”，核心能力分两层：

1. **Memory 层（召回 + 过滤 +（可选）图扩展 + 重排）**：入口是 `POST /search`。  
   - 典型用途：Agent 运行时给 LLM 补证据（你不会在这里做 QA 判题）。
2. **Graph 层（强类型 TKG：实体/事件/证据/时间片…）**：入口是一组 `/graph/v0/*`、`/graph/v1/*`。  
   - 典型用途：需要“可解释结构”和“精确过滤/枚举/时间轴”的应用。

一句话：**`/search` 解决“模糊召回”，Graph API 解决“结构化精确查询与证据链”。**

### 1.2 你需要关心的最小集成路径

你不需要一上来就用全套接口。最小可用集成是：

1. 写入（推荐：会话结束时一次性写入）  
   - **高层接入（推荐）**：`POST /ingest/dialog/v1`（SDK 的 `commit()` 走此端点；也可直调 HTTP）。  
   - **低层接入（兜底）**：直接 `POST /write` 写 `MemoryEntry`（你需要自己决定写什么、怎么切分）。
2. 检索（Agent 运行时）  
   - **高层接入（推荐）**：`POST /retrieval/dialog/v2`（服务端负责多路召回/融合/可选 QA）。  
   - **低层接入（兜底）**：`POST /search` 返回 `hits`（证据候选）+ `neighbors`（可选图扩展）+ `trace`（调试）。

### 1.3 三套检索入口的差异（必须说清）

这里是一个常见误解来源，直接写死：

- `POST /retrieval/dialog/v2`：**对话检索高阶编排**（多路召回 + 融合 + 可选图解释 + 可选 QA），这是默认推荐入口。
- `POST /search`：**向量召回（Qdrant ANN）为主**，可选叠加 BM25、图扩展（Neo4j）与时间衰减重排。适合自然语言“隐式”查询。
- `POST /graph/v1/search`：**图谱侧全文索引/结构化事件搜索**（Neo4j 侧），更偏“关键词/明确实体/明确短语”。它不是向量近似召回的替代品。

所以：如果你的 query 大多是“隐式语义”（用户自然语言问题），**不要指望 Graph-first 直接召回**；正确路线通常是：

1) `/retrieval/dialog/v2` 直接走高阶编排（推荐）。  
2) 如果你要自定义融合：`/search` 先召回 seeds →（可选）图扩展/解释 → 再做融合/重排/裁剪。

### 1.4 API 全景图（架构师视图）

#### 纯文本结构树 (Text Tree)
```text
Memory Server (Service Root)
│
├── 📦 1. 写入与生命周期 (Write & Lifecycle)
│   ├── POST /write                 (原子写入：存文本/向量)
│   ├── POST /update                (更新条目)
│   ├── POST /delete                (删除条目)
│   ├── POST /link                  (创建关联)
│   ├── POST /batch_delete          (批量删除)
│   ├── POST /memory/v1/clear       (按 tenant 清除记忆，支持 dry run)
│   └── POST /rollback              (版本回滚)
│
├── 🔍 2. 核心检索 (Core Search)
│   ├── POST /search                (★ 主入口：混合检索 + 图扩展)
│   ├── POST /timeline_summary      (时间轴摘要)
│   ├── POST /speech_search         (语音关键词搜索)
│   ├── POST /entity_event_anchor   (时空锚点定位)
│   └── POST /object_search         (视觉对象搜索)
│
├── 🕸️ 3. 图谱专区 (Graph / TKG)
│   ├── POST /graph/v1/search       (结构化事件搜索)
│   ├── POST /graph/v0/upsert       (图节点写入)
│   ├── GET  /graph/v0/events/{id}  (事件详情)
│   ├── GET  /graph/v0/entities/{id}(实体详情)
│   └── GET  /graph/v0/explain/*    (证据链解释)
│
├── 🤖 4. Agent SDK 专用 (Agent Integration)
│   ├── POST /ingest/dialog/v1      (会话提交)
│   ├── GET  /ingest/jobs/{id}      (任务状态)
│   └── POST /retrieval/dialog/v2   (会话检索)
│
└── ⚙️ 5. 配置与运维 (Ops)
    ├── GET  /health                (健康检查)
    ├── GET  /metrics               (监控指标)
    ├── GET  /config                (核心配置快照)
    ├── PATCH /config               (批量热更新)
    └── POST /config/search/*       (动态调参)
```

#### 系统功能拓扑图
```mermaid
graph LR
    %% 样式定义
    classDef base fill:#f9f9f9,stroke:#333,stroke-width:1px;
    classDef core fill:#e3f2fd,stroke:#1565c0,stroke-width:2px;
    classDef agent fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px;
    classDef graph_style fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px;

    Server(Memory Server):::base

    %% 模块分组
    subgraph Core_Search [🔍 通用检索模块]
        direction TB
        S1[POST /search]:::core
        S2[POST /timeline_summary]:::core
    end

    subgraph Atomic_Write [📦 原子写入模块]
        direction TB
        W1[POST /write]:::base
        W2[POST /update]:::base
        W3[POST /delete]:::base
    end

    subgraph Graph_TKG [🕸️ 图谱 TKG 模块]
        direction TB
        G1[POST /graph/v1/search]:::graph_style
        G2[POST /graph/v0/upsert]:::graph_style
        G3[GET /graph/v0/events]:::graph_style
    end

    subgraph Agent_SDK [🤖 SDK 专用接口]
        direction TB
        A1[POST /ingest/dialog/v1]:::agent
        A2[POST /retrieval/dialog/v2]:::agent
    end

    %% 连接关系
    Server --- Core_Search
    Server --- Atomic_Write
    Server --- Graph_TKG
    Server --- Agent_SDK

    %% 简单的说明连线
    A1 -.->|底层调用| W1
    A1 -.->|底层调用| G2
    S1 -.->|包含| G1
```

#### 模块职责速查
| 模块 | 核心职责 | 谁来用？ |
| :--- | :--- | :--- |
| **Agent SDK 专用** | **傻瓜式接入**。只暴露"会话"概念，屏蔽底层图与向量细节。 | **Python 业务开发 (90%)** |
| **通用检索** | **能力全集**。提供最灵活的混合检索参数 (topk, weights, filters)。 | 搜索重度用户 / 高级 Agent |
| **原子写入** | **数据底座**。不限数据格式 (Note, WebPage, Code)，怎么存怎么写。 | 爬虫 / 笔记应用开发 |
| **图谱 TKG** | **结构化数据**。直接操作点、边、事件、时间片。 | 前端可视化 / 深度推理引擎 |

---

## 2. 鉴权与安全

本服务的“安全”分三层：**租户隔离 → 鉴权（Token/JWT） → 变更操作签名（HMAC）**。你需要根据部署配置选择对应集成方式。

#### 安全校验流程图
```mermaid
graph TD
    Req[Request 进入] --> Header{检查 X-Tenant-ID}
    Header -- 缺失 --> 400[400 Bad Request]
    Header -- 存在 --> Auth{Auth Enabled?}
    
    Auth -- False --> Sign{需签名?}
    Auth -- True --> Token{Token 有效?}
    
    Token -- 无效/过期 --> 401[401 Unauthorized]
    Token -- 有效 --> Sign
    
    Sign -- 不需要 --> Limit{限流检查}
    Sign -- 需要 --> HMAC{签名正确?}
    
    HMAC -- 错误 --> 401[401 Signature Error]
    HMAC -- 正确 --> Limit
    
    Limit -- 触发 --> 429[429 Too Many Requests]
    Limit -- 通过 --> API[进入业务逻辑]
    
    style Req fill:#e3f2fd,stroke:#1565c0,stroke-width:2px
    style API fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px
    style 400 fill:#ffebee,stroke:#c62828
    style 401 fill:#ffebee,stroke:#c62828
    style 429 fill:#ffebee,stroke:#c62828
```


### 2.1 必需 Header（所有请求都应带）

| Header | 必需 | 说明 |
| --- | --- | --- |
| `Content-Type` | 是（POST/PUT/PATCH） | 固定 `application/json` |
| `Authorization` | 推荐 | `Bearer <token>`，SaaS 标准鉴权头 |
| `X-API-Token` | 可选 | 兼容旧客户端/本地部署（与 Authorization 二选一） |
| `X-Tenant-ID` | 视配置 | `auth.enabled=false` 时 **必须**；`auth.enabled=true` 时服务端以 token 解析为准（此 header 仅用于排障） |
| `X-Request-ID` | 推荐 | 请求追踪 ID（若缺失服务端会生成并回传） |

### 2.2 Token / JWT 鉴权（可选）

服务端配置由 `modules/memory/api/server.py` 读取运行时配置：

- `auth.enabled=false`：不校验 token，但会强制要求 `X-Tenant-ID`，并以其作为租户边界。
- `auth.enabled=true`：需要 `Authorization: Bearer <token>` 或 `X-API-Token`（或配置的 header 名称），租户从以下路径解析：
  - JWT：按 `jwks_url/audience/issuer/tenant_claim` 等校验并取 tenant；
  - token_map：静态 token → tenant 映射；
  - static_token：单一 token + tenant_id 配置。

**JWT Scope（建议）**
- `scopes` / `scope`：权限列表（如 `memory.read`, `memory.write`, `memory.clear`, `memory.admin`）

> 你不需要猜：服务端会用 `401` 明确告诉你是 `missing_token / invalid_token / unauthorized / tenant_claim_missing`。

### 2.3 变更操作签名（HMAC，按需启用）

当 `auth.signing.required=true` 时，所有“**写/改/删/配置变更**”接口会额外要求签名，防止误写与重放：

- Header 名（默认）：
  - `X-Signature-Ts`：秒级 Unix 时间戳（整数）
  - `X-Signature`：HMAC-SHA256 十六进制摘要
- 时间偏移容忍：默认 `±300s`（可配置）

签名计算方式（与服务端一致）：

```text
payload = f"{ts}.{request_path}" + "." + raw_request_body_bytes
signature = hex(hmac_sha256(secret, payload))
```

其中：
- `request_path` 只包含路径（例如 `/write`），不含 host/query；
- `raw_request_body_bytes` 是原始请求体字节串（注意 JSON 空格/字段顺序会影响签名；建议固定序列化方式）；
- `secret` 由服务端按 tenant 选择（tenant 专属 secret 或 default_secret）。

### 2.4 安全相关的“非功能行为”

- **请求体大小限制**：超过阈值直接 `413`（服务端可配置，默认 10MiB 量级）。
- **写接口限流**：仅对“变更接口”限流；触发返回 `429` + `Retry-After: 60`。
- **高成本接口熔断**：`/search`、`/timeline_summary`、`/graph/v1/search` 等属于高成本端点：
  - 连续失败会短暂熔断，返回 `503 temporarily unavailable` + `Retry-After`；
  - 单次执行有超时上限（默认 15s，超时为 `504`）。

### 2.5 BYOK（服务端托管）

结论写死：**BYOK 密钥不在客户端/SDK 传递**，只在服务端解析与调用。

- 请求体/请求头不得携带 `provider/api_key/model` 等 BYOK 字段。
- 服务端通过 `api_token -> api_key_id` 解析控制面绑定，确定 provider/model。
- `with_answer=true`：若绑定存在则用 BYOK；否则回落平台托管模型。
- 密钥不会出现在日志/响应；对外只返回统计字段（如 `byok_route`/`credential_fingerprint` 等）。

---

## 3. 快速开始（最小闭环）

本节目标：你复制粘贴就能跑通一条“写入 → 检索”的闭环，并理解返回结构。

### 3.1 基础：健康检查

> SaaS 网关模式：请额外带 `Authorization: Bearer <token>`，并建议带 `X-Request-ID` 以便链路追踪。

```bash
curl -sS "http://127.0.0.1:8000/health" -H "X-Tenant-ID: t1"
```

### 3.2 写入：`POST /write`（最小可用）

> 注意：写入接口可能要求签名（取决于 `auth.signing.required`）。下例省略签名，适用于未启用签名的开发环境。

```bash
curl -sS "http://127.0.0.1:8000/write" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: t1" \
  -H "Authorization: Bearer <token>" \
  -d '{
    "upsert": true,
    "entries": [
      {
        "kind": "semantic",
        "modality": "text",
        "contents": ["用户喜欢苹果"],
        "metadata": {
          "user_id": ["u:1001"],
          "memory_domain": "dialog",
          "source": "manual",
          "timestamp": 1734775200
        }
      }
    ]
  }'
```

### 3.3 检索：`POST /search`

```bash
curl -sS "http://127.0.0.1:8000/search" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: t1" \
  -H "Authorization: Bearer <token>" \
  -d '{
    "query": "他喜欢吃什么？",
    "topk": 10,
    "expand_graph": true,
    "graph_backend": "memory",
    "filters": {
      "tenant_id": "t1",
      "user_id": ["u:1001"],
      "user_match": "any",
      "memory_domain": "dialog",
      "modality": ["text"]
    }
  }'
```

你会得到：
- `hits[]`：候选列表（每条含 `id/score/entry`）
- `neighbors`：可选图扩展结果（用于解释与邻域补证据）
- `trace`：调试信息（实验/排障用；不保证稳定字段）

### 3.4 Graph-first：`POST /graph/v1/search`（结构化事件候选）

```bash
curl -sS "http://127.0.0.1:8000/graph/v1/search" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: t1" \
  -H "Authorization: Bearer <token>" \
  -d '{
    "query": "Caroline 喜欢什么画",
    "topk": 10,
    "include_evidence": true
  }'
```

---

## 4. 核心概念与数据契约

### 4.1 隔离与归属：Tenant / User Token / Domain / Run

#### 数据隔离层级模型
```mermaid
graph TD
    Tenant[🏢 Tenant 租户] -->|物理隔离| User[👤 User 用户]
    User -->|逻辑隔离| Domain[OLD: 业务域 (Domain)]
    
    subgraph Scope_Control [Scope 控制]
        Domain -->|分类存储| Entry_A[记忆 A]
        Domain -->|分类存储| Entry_B[记忆 B]
        Domain -->|Session 隔离| Run[🏃 Run/Session]
        Run -->|临时上下文| Entry_C[记忆 C]
    end
    
    style Tenant fill:#e1f5fe,stroke:#0288d1
    style User fill:#e0f2f1,stroke:#00897b
    style Run fill:#fff3e0,stroke:#f57c00
```


| 概念 | 字段 | 作用 | 备注 |
| --- | --- | --- | --- |
| 租户隔离 | `X-Tenant-ID` 或 token 中 tenant | 数据硬隔离边界 | 租户混用=灾难 |
| 用户隔离 | `filters.user_id[]` / `metadata.user_id[]` | 同租户内的强隔离 principal | 可支持多身份（`u:*` + `p:*`） |
| 业务域隔离 | `filters.memory_domain` / `metadata.memory_domain` | 同用户的不同业务域 | 示例：`dialog/profile/coding` |
| 会话/任务隔离 | `filters.run_id` / `metadata.run_id` | 强约束“只在某次会话/任务内” | benchmark/实验强烈建议使用 |

### 4.2 MemoryEntry（/write 的基本写入单位）

`POST /write` 的 `entries[]` 每一项都将被校验为 `MemoryEntry`（见 `modules/memory/contracts/memory_models.py`）。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `id` | `string` | 否 | 不传则服务端生成 UUID；可传“逻辑 id”，配合 `return_id_map=true` 获取映射 |
| `kind` | `"episodic" \| "semantic"` | 是 | 事件类/语义事实类 |
| `modality` | `"text" \| "image" \| "audio" \| "structured"` | 是 | 模态 |
| `contents` | `string[]` | 是 | 主文本在 `contents[0]`（必须是数组） |
| `vectors` | `{[name: string]: number[]}` | 否 | 预计算向量（缺省则服务端 embedding） |
| `metadata` | `object` | 是 | 任意键值；建议包含下面的 scoping 字段 |

建议的 `metadata` 最小集合（强烈建议遵守）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `tenant_id` | `string` | 可省略（服务端会从鉴权上下文回填），但建议显式写 |
| `user_id` | `string[]` | 用户 token 列表 |
| `memory_domain` | `string` | 业务域 |
| `run_id` | `string` | 会话/任务 id（可选） |
| `timestamp` | `number` | Unix 秒级时间戳（可选；用于时序/recency） |
| `source` | `string` | 来源标识（例如 `manual/extraction/...`） |

### 4.3 SearchFilters（/search 的过滤条件）

`POST /search` 的 `filters` 会被校验为 `SearchFilters`（见 `modules/memory/contracts/memory_models.py`）。常用字段如下：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `tenant_id` | `string` | 强制租户边界（建议与 header/token 一致） |
| `user_id` | `string[]` | 用户 token 列表 |
| `user_match` | `"any" \| "all"` | 用户 token 匹配策略（默认 `any`） |
| `memory_domain` | `string` | 业务域 |
| `run_id` | `string` | 会话/任务隔离 |
| `modality` | `string[]` | 过滤模态（`text/image/audio/structured`） |
| `time_range` | `{gte?: any, lte?: any}` | 时间范围（通常是 Unix 秒/毫秒；以写入为准） |
| `memory_type` | `string[]` | `["episodic","semantic"]` |
| `source` | `string[]` | 来源过滤（例如 `["m3","mem0","ctrl"]`，以及你们内部索引来源） |
| `entities` | `string[]` | 实体过滤（如果写入时做过实体标注） |
| `published` | `boolean` | 仅返回已发布节点（默认 `true`；`false` 仅用于内部排障） |
| `topic_path` | `string[]` | 主题路径过滤（`travel/japan` 等，硬过滤） |
| `tags` | `string[]` | 受控标签过滤（OR 语义） |
| `keywords` | `string[]` | 关键词过滤（OR 语义） |
| `time_bucket` | `string[]` | 时间桶过滤（如 `YYYY`/`YYYY-MM`/`YYYY-MM-DD`） |
| `tags_vocab_version` | `string` | 标签词表版本过滤（如 `v1`） |

### 4.4 /search 的工作方式（可解释版本）

`POST /search` 的核心是“**先召回，再扩展，再重排**”：

#### 混合检索漏斗图
```mermaid
graph LR
    Query(User Query) --> ANN[1. 向量近似召回<br/>Qdrant]
    Query --> Graph[2. 倒排/图检索<br/>Neo4j]
    
    ANN -->|TopK Seeds| Expansion{3. 扩展图?}
    Graph -->|Hits| Rerank
    
    Expansion -- Yes --> Neighbors[各 Seed 的由近及远邻居]
    Expansion -- No --> Rerank
    
    Neighbors --> Rerank[4. 混合重排 <br/> Reranker]
    
    subgraph Rerank_Factors [打分因子]
        Score_Vec[向量分]
        Score_BM25[关键词分]
        Score_Time[时间衰减]
        Score_Graph[图结构分]
    end
    
    Rerank_Factors -.-> Rerank
    Rerank --> Final[最终 Evidence 列表]

    style Query fill:#e3f2fd,stroke:#1565c0
    style Final fill:#e8f5e9,stroke:#2e7d32
    style Rerank_Factors fill:#fff3e0,stroke:#ef6c00,stroke-dasharray: 5 5
```


1. 向量召回（Qdrant ANN）：从候选集合里取 topK seeds  
2.（可选）图扩展（Neo4j）：`expand_graph=true` 时从 seeds 扩展邻域，补充相关证据/节点  
3. 重排：融合向量/BM25/图信号/时间衰减（权重可通过 `/config/search/rerank` 热更新）

`graph_backend`：
- `memory`：使用通用 Memory 图扩展（默认，保持兼容）
- `tkg`：使用 TKG 图扩展（更结构化，但需要对应图已写入）

---

## 5. API 参考（HTTP）

> 规则：每个端点都写清楚 Purpose / Auth / Request / Response / Errors。  
> 说明：下文“需要签名”仅在 `auth.signing.required=true` 时生效。
>
> 公开范围提示（写死，防误用）：
> - **对外稳定面**：`/ingest/dialog/v1`、`/ingest/jobs/*`、`/ingest/sessions/*`、`/retrieval/dialog/v2`、`/search`、`/write/update/delete/link/batch_*`、`/graph/v1/search`、`/graph/v0/*`（只读 GET 类）。
> - **内部/诊断端点**：`/graph/v0/upsert`、`/config/*`、`/admin/*`、`/graph/v0/admin/*`、`/equiv/*`、`/timeline_summary`、`/speech_search`、`/object_search`、`/memory/v1/*`（Phase 4 beta；其中 `/memory/v1/clear` 为变更接口）、`/memory/state/*`（Phase 3 beta，需白名单场景）。

### 5.1 健康与指标

#### 5.1.1 健康检查（GET `/health`）

- Purpose：深度健康检查（vectors/graph/LLM Provider/磁盘）
- Auth：需要（与部署一致；开发环境仅需 `X-Tenant-ID`）
- Response（HTTP 200 OK 或 503 Service Unavailable）：

```json
{
  "status": "ok",
  "timestamp": "2026-01-07T14:28:00Z",
  "dependencies": {
    "vectors": { "status": "ok" },
    "graph": { "status": "ok", "endpoint": "bolt://127.0.0.1:7687" },
    "llm_provider": {
      "status": "ok",
      "provider": "openrouter",
      "auth": { "status": "ok", "label": "my-key" },
      "balance": {
        "status": "ok",
        "total_credits_usd": 16.00,
        "used_usd": 12.50,
        "remaining_usd": 3.50,
        "threshold_usd": 1.00
      },
      "latency_ms": 145
    },
    "disk": {
      "status": "ok",
      "path": "/data/moyan",
      "total_mb": 51200.00,
      "used_mb": 40960.00,
      "free_mb": 10240.00,
      "threshold_mb": 512.0
    }
  }
}
```

状态码逻辑：
- **200 OK**：所有依赖检查通过（`status="ok"`）
- **503 Service Unavailable**：任一依赖失败（`status="fail"`）

错误码速查：
| 组件 | 错误码 | 含义 |
|------|--------|------|
| LLM Auth | `API_KEY_MISSING` | 环境变量未配置 |
| LLM Auth | `AUTH_FAILED` | Key 无效 (401/403) |
| LLM Auth | `CONNECTION_FAILED` | 网络不可达 |
| LLM Balance | `BALANCE_BELOW_THRESHOLD` | 余额低于阈值 |
| LLM Balance | `CREDITS_API_FAILED` | 余额查询接口异常(非200) |
| Disk | `PATH_NOT_ACCESSIBLE` | 路径不存在或无权限 |
| Disk | `SPACE_BELOW_THRESHOLD` | 剩余空间低于阈值 |

#### 5.1.2 指标（GET `/metrics`，GET `/metrics_prom`）

- Purpose：服务端指标
- Auth：需要
- Response：
  - `/metrics` 返回 JSON
  - `/metrics_prom` 返回 Prometheus 文本

#### 5.1.3 API 列表（GET `/api/list`）

- Purpose：返回当前服务端可用的 HTTP 端点清单（按业务域分组），用于网关/客户端自发现与排障。
- Auth：需要 `memory.read`；默认不暴露 `memory.admin` 端点。
  - 当 `include_internal=true` 时：仅当调用方具备 `memory.admin`（或服务端关闭鉴权）才会返回内部/管理端点。
- Query：
  - `category`（可选）：只返回某个业务域（如 `search` / `write` / `graph` / `config` / `admin` 等）。
  - `include_internal`（可选，默认 `false`）：是否包含内部/管理端点（见上方权限说明）。
- Response（HTTP 200）：

```json
{
  "version": "1.0",
  "generated_at": "2026-01-07T12:00:00+00:00",
  "service": { "name": "memory", "base_url": "http://127.0.0.1:8000" },
  "categories": [
    {
      "id": "search",
      "name": "Core Search",
      "endpoints": [
        {
          "path": "/search",
          "methods": ["POST"],
          "category": "search",
          "auth_scope": "memory.read",
          "public": false,
          "missing_scope_mapping": false
        }
      ]
    }
  ],
  "ungrouped": []
}
```

字段说明：
- `auth_scope`：该路由要求的最小 scope（来源于服务端的 scope 映射表）。
- `public`：是否属于 `PUBLIC_PATHS`（无需鉴权的公开端点；默认极少）。
- `missing_scope_mapping`：是否缺少显式的 scope 映射（用于发现“漏配鉴权规则”的端点）。

### 5.2 会话提交（POST `/ingest/dialog/v1`）

- Purpose：提交“会话增量 turns”，触发 Stage2/Stage3 异步管线
- Auth：需要；写入类端点，可能被限流；签名策略取决于部署（`auth.enabled=false` 时必须带 `X-Tenant-ID`）
- Request（body）：

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `session_id` | `string` | 是 | - | 会话 ID（幂等边界） |
| `user_tokens` | `string[]` | 是 | - | 用户身份 tokens |
| `memory_domain` | `string` | 否 | `dialog` | 业务域 |
| `turns` | `object[]` | 是 | - | turn 列表（见下方 Turn 契约） |
| `commit_id` | `string \| null` | 否 | `null` | 幂等 key；重复提交返回同一 job |
| `cursor.base_turn_id` | `string \| null` | 否 | `null` | 客户端已提交到的 turn 位置 |
| `client_meta` | `object \| null` | 否 | `null` | `client_tz/client_clock_source/import_mode/overwrite_existing/llm_mode/llm_provider/llm_model/llm_api_key/llm_base_url` |
| `llm_policy` | `string` | 否 | `require` | `require \| best_effort` |

Turn 契约（推荐）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `turn_id` | `string` | 建议 | 同 session 内唯一、可排序 |
| `role` | `string` | 建议 | `user/assistant/tool/system` |
| `text` | `string` | 是 | 原文，不要改写 |
| `timestamp_iso` | `string` | 强烈建议 | RFC3339（含时区 offset） |
| `name` | `string` | 否 | 参与者/工具名 |
| `attachments` | `object[]` | 否 | 多模态引用（ref/sha256 等） |
| `meta` | `object` | 否 | 上游 message/tool 关联信息 |

- Response：

```json
{
  "ok": true,
  "session_id": "sess_001",
  "job_id": "job_abc123",
  "accepted_turns": 12,
  "deduped_turns": 0,
  "status": "RECEIVED"
}
```

注意事项：
- `timestamp_iso` 缺失会导致 `time_quality=logical_only`，时序能力退化。
- `client_meta.import_mode=true` 表示历史导入/回放，服务端会标记 `time_quality=imported` 并跳过 skew 判定。
- `commit_id` 重复提交会直接返回旧 job（`accepted_turns=0`）。
- `client_meta.llm_*` 传入时，服务端优先使用请求中的 LLM 配置（视为 BYOK）；未提供则走平台默认配置。
- `client_meta.overwrite_existing=true` 将强制覆盖同 `session_id` 的历史写入，适用于重跑/纠错；建议配合新的 `commit_id`。
- 默认行为：`POST /ingest/dialog/v1` 始终快速返回 `202 Accepted`，仅表示“任务已接收”；Stage2/Stage3 在服务端异步执行。
- `wait=true` 同步等待语义已取消（会返回 `400 wait_not_supported`）。如需确认完成，请轮询 `GET /ingest/jobs/{job_id}`。
- `POST /ingest/jobs/execute` 为内部兼容接口（仅 admin/signed），仅用于手动触发入队，不对外推荐使用。

### 5.3 写入任务状态（GET `/ingest/jobs/{job_id}`）

- Purpose：查询异步管线状态
- Auth：需要
- Response：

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

`time_quality` 枚举：`trusted | suspect | logical_only | imported`

### 5.4 会话状态（GET `/ingest/sessions/{session_id}`）

- Purpose：查询会话级聚合状态（含时间可信度汇总）
- Auth：需要
- Response：

```json
{
  "session_id": "sess_001",
  "latest_job_id": "job_abc123",
  "latest_status": "COMPLETED",
  "cursor_committed": "t0012",
  "time_quality_summary": "trusted"
}
```

### 5.5 会话检索（POST `/retrieval/dialog/v2`）

- Purpose：对话检索高阶编排（多路召回 + 融合 + 可选 QA）
- Auth：需要（`auth.enabled=false` 时必须带 `X-Tenant-ID`）；`with_answer=true` 可能需要额外 scope（配置项 `with_answer.required_scope`）
- Request（body）：

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `query` | `string` | 是 | - | 用户问题 |
| `user_tokens` | `string[]` | 是 | - | 用户身份 tokens |
| `memory_domain` | `string` | 否 | `dialog` | 业务域 |
| `run_id` | `string \| null` | 否 | `null` | 会话/任务 ID |
| `strategy` | `string` | 否 | `dialog_v2` | 策略名 |
| `topk` | `number` | 否 | `30` | 证据条数 |
| `debug` | `boolean` | 否 | `false` | 调试信息 |
| `with_answer` | `boolean` | 否 | `false` | 让服务端生成答案 |
| `task` | `string` | 否 | `GENERAL` | 任务类型 |
| `llm_policy` | `string` | 否 | `best_effort` | `require \| best_effort` |
| `backend` | `string` | 否 | `tkg` | `tkg \| memory` |
| `tkg_explain` | `boolean` | 否 | `true` | 是否返回图解释 |
| `entity_hints` | `string[] \| null` | 否 | `null` | 实体提示 |
| `time_hints` | `object \| null` | 否 | `null` | 时间提示 |
| `client_meta` | `object \| null` | 否 | `null` | `llm_mode/llm_provider/llm_model/llm_api_key/llm_base_url` |
| `candidate_k` | `number \| null` | 否 | `50` | 候选 union 大小（dialog_v2 内部粗召回上限） |
| `seed_topn` | `number \| null` | 否 | `15` | 送入 explain / QA 的前置种子数 |
| `e_vec_oversample` | `number \| null` | 否 | `3` | utterance 向量路由 oversample 倍数 |
| `graph_cap` | `number \| null` | 否 | `5` | explain 扩展时参与图信号的 seed 数上限 |
| `rrf_k` | `number \| null` | 否 | `90` | RRF 融合常数 |
| `qa_evidence_cap_l2` | `number \| null` | 否 | `12` | QA 二级证据上限 |
| `qa_evidence_cap_l4` | `number \| null` | 否 | `12` | QA 四级证据上限 |
| `enable_event_route` | `boolean \| null` | 否 | `true` | 是否启用 `event_search_event_vec` 路由 |
| `enable_evidence_route` | `boolean \| null` | 否 | `true` | 是否启用 `event_search_utterance_vec` 路由 |
| `enable_knowledge_route` | `boolean \| null` | 否 | `true` | 是否启用 `fact_search` 路由 |
| `enable_entity_route` | `boolean \| null` | 否 | `true` | 是否启用 `entity_route` |
| `enable_time_route` | `boolean \| null` | 否 | `true` | 是否启用 `time_route` |
| `dialog_v2_weights` | `object \| null` | 否 | `null` | 覆盖各路融合权重（如 `event_vec/vec/knowledge/entity/time/recency/signal`） |
| `dialog_v2_reranker` | `object \| null` | 否 | `null` | 覆盖 reranker 配置（如 `enabled/engine/stage/score_mode/rerank_pool_size/...`） |
| `dialog_v2_test_ablation` | `object \| null` | 否 | `null` | 仅实验使用；用于关闭指定 route / signal / backlink |

- Response（摘要）：

```json
{
  "strategy": "dialog_v2",
  "query": "我什么时候开会？",
  "evidence": ["conv-001_t0001"],
  "evidence_details": [
    { "text": "用户提到明天上午10点有会议", "score": 0.88, "source": "E_vec" }
  ],
  "answer": null,
  "debug": {},
  "usage": {
    "total": { "prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160, "cost_usd": null },
    "llm": { "prompt_tokens": 80, "completion_tokens": 40, "total_tokens": 120, "cost_usd": null },
    "embedding": { "prompt_tokens": 40, "completion_tokens": 0, "total_tokens": 40, "cost_usd": null },
    "billable": true
  }
}
```

**`evidence_details` 字段（dialog_v2 完整说明）**：
- `event_id`：逻辑事件 ID（对标 benchmark）；未映射时可能为 `null`。
- `tkg_event_id`：TKG 事件 ID（存在则用于 explain）。
- `score`：融合后的最终分数。
- `source`：主来源（如 `event_search` / `fact_search` / `reference_trace` / `event_search_event_vec` / `event_search_utterance_vec` / `utterance_search_unmapped`）。
- `text`：证据文本（短摘要或原句片段）。
- `timestamp`：证据时间（ISO 字符串）。
- `_base_score`：主路召回得分（未开启时可能为 `null`）。
- `_preselect_score`：rerank / final score 之前的粗排分。
- `_match_fidelity_score`：query-candidate fidelity 打分。
- `_recency_score`：时间新鲜度加权（未开启时可能为 `null`）。
- `_rerank_score`：若启用 reranker，则为 reranker 归一化得分。
- `_multi_bonus`：多路命中统计项（当前仅调试使用）。
- `sources`：命中的路由集合（如 `["graph","vec","knowledge"]`）。
- `route_scores`：各路得分明细 `{event_vec, vec, knowledge, entity, time}`。
- `evaluation_event_ids`：评测口径下与该证据关联的逻辑事件 ID 列表。
- `tkg_explain`：当 `tkg_explain=true` 时返回图解释 bundle（含 `event/entities/places/timeslices/evidences/utterances/knowledge`）。
- `unmapped_to_event`：仅“未映射证据”返回 `true`。
- `evidence_id`/`utterance_id`：未映射证据的原始索引 ID（可回放）。

`debug=true` 时的补充字段：
- `evaluation_evidence`：按 benchmark 评测口径归一后的逻辑事件 ID 列表。
- `debug.plan.route_toggles`：本次请求实际启用的 route 开关。
- `debug.plan.reranker`：reranker 是否启用、是否生效、stage、score_mode、latency 等。
- `debug.candidate_stats` / `debug.candidate_details`：候选 union、selection、rerank pool 和每个 candidate 的细粒度调试信息；仅供实验与排障使用，不承诺稳定。

`dialog_v2_test_ablation` 结构（实验接口，行为可能调整）：

```json
{
  "disabled_routes": ["event", "knowledge"],
  "disabled_backlinks": ["event"],
  "disabled_signals": ["graph_signal", "recency"],
  "source_native_only": false
}
```

语义说明：
- `disabled_routes`：完全关闭对应 route 的执行。当前允许值：`event / evidence / knowledge / entity / time`。
- `disabled_backlinks`：关闭“证据回链 Event”的路径。当前仅 `event` 有实际效果，会同时关闭 `tkg_explain`/`graph_signal`。
- `disabled_signals`：关闭对应打分信号。当前允许值：`event / evidence / knowledge / entity / time / recency / timestamp / graph_signal`。
- `source_native_only`：保留 source-native candidate，不再强制把 utterance / fact 命中映射回逻辑事件。

稳定性说明：
- 推荐正式流量使用 `strategy=dialog_v2`。
- `strategy=dialog_v2_test`、`dialog_v2_test_ablation` 与 `dialog_v2_reranker` 主要面向 benchmark / 实验，不建议作为对外稳定契约依赖。

BYOK 行为（基于 `client_meta`）：
- 如果 `client_meta.llm_*` 能解析出 LLM 配置（`llm_provider/llm_model/llm_api_key`），本次请求优先使用该配置（视为 BYOK 路径），`llm_mode` 仅作来源标记。
- 若 `client_meta` 缺省或配置不完整/解析失败，则回落平台默认配置（环境变量/配置文件）。

Usage 回执：
- 默认返回 `usage`（请求级聚合），`debug=true` 时可能包含更详细的 `usage.details`。
- OpenRouter 计费：当底层为 OpenRouter 时，会使用 `/api/v1/generation` 获取真实 token 与 cost 并回填到 `usage.cost_usd`。

补充说明：
- 若仅命中证据且未能回链 Event，`evidence_details` 将返回 `unmapped_to_event=true`，此类条目可能没有 `event_id`，但仍可用于回放/QA。

### 5.6 检索（POST `/search`）

- Purpose：混合检索（向量召回 + 可选图扩展 + 重排）
- Auth：需要（高成本端点，可能 `503/504`）
- Request（body）：

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `query` | `string` | 是 | - | 自然语言 query |
| `topk` | `number` | 否 | `10` | 返回 hits 数 |
| `expand_graph` | `boolean` | 否 | `true` | 是否扩展邻域 |
| `graph_backend` | `string` | 否 | `memory` | `memory \| tkg` |
| `threshold` | `number \| null` | 否 | `null` | 召回阈值（向量相似度门限） |
| `graph_params` | `object \| null` | 否 | `null` | 图扩展参数（覆盖默认） |
| `filters` | `object \| null` | 否 | `null` | 过滤条件（`SearchFilters`） |

- Response（`SearchResult`）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `hits` | `[{id, score, entry}]` | 候选列表 |
| `neighbors` | `object` | 图扩展结果摘要（可用于解释/可视化） |
| `hints` | `string` | 面向 LLM 的压缩提示（可为空） |
| `trace` | `object` | 调试信息（字段不保证稳定） |

### 5.7 时间线摘要（POST `/timeline_summary`）

- Purpose：按时间粒度聚合检索结果，生成 timeline-friendly 的候选集合
- Auth：需要（高成本端点）
- Request（body）：`query/filters/start_time/end_time/max_segments/granularity/include_semantic/topk_per_segment/topk_search/graph_params`
- Response：结构化的 timeline 结果（实验接口，字段可能随版本演进）

### 5.8 语音搜索（POST `/speech_search`）

- Purpose：对语音/对话类证据做关键词检索（更偏精确）
- Request：`keywords[]` + 可选 `speaker/time_range/filters/topk`

### 5.9 实体-事件锚点（POST `/entity_event_anchor`）

- Purpose：根据实体 + 动作/时间提示，定位最相关的 Event（用于“什么时候发生了 X”一类问题）
- Request：`entity`（必填）+ 可选 `action/time_hint/filters/topk/graph_params`

### 5.10 目标/物体搜索（POST `/object_search`）

- Purpose：面向视觉/多模态对象检索的统一入口（实验接口）
- Request：`objects[]`（必填）+ 可选 `scene/query/modalities/filters/topk/graph_params`

### 5.11 写入（POST `/write`）

- Purpose：批量写入 `MemoryEntry`（向量存储 + 版本化）
- Auth：需要；**可能需要签名**
- Request（body）：

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `entries` | `object[]` | 是 | - | `MemoryEntry` 列表 |
| `links` | `object[] \| null` | 否 | `null` | `Edge` 列表 |
| `upsert` | `boolean` | 否 | `true` | 是否 upsert |
| `return_id_map` | `boolean` | 否 | `false` | 返回逻辑 id → UUID 映射 |

- Response：版本信息（`Version`），若 `return_id_map=true` 则额外包含 `id_map`。

### 5.12 更新（POST `/update`）

- Purpose：更新记忆条目（deep-merge patch）
- Auth：需要；**可能需要签名**
- Request：`id`（必填）+ `patch`（必填）+ 可选 `reason/confirm`
- Errors：安全策略冲突返回 `409`（`SafetyError`）

### 5.13 删除（POST `/delete`）

- Purpose：软删/硬删
- Auth：需要；**可能需要签名**
- Request：`id`（必填）+ 可选 `soft=true/reason/confirm`

### 5.14 建边（POST `/link`）

- Purpose：在 Memory 图中创建显式关系边
- Auth：需要；**可能需要签名**
- Request：`src_id/dst_id/rel_type`（必填）+ 可选 `weight/confirm`

### 5.15 回滚（POST `/rollback`）

- Purpose：回滚到指定版本（实验/危险）
- Auth：需要；**可能需要签名**
- Request：`version`（必填）

### 5.16 批量删除（POST `/batch_delete`）

- Purpose：批量删除（逐条 best-effort；有冲突时返回 `409`）
- Auth：需要；**可能需要签名**
- Request：`ids[]`（必填）+ 可选 `soft/reason/confirm`

### 5.17 批量建边（POST `/batch_link`）

- Purpose：批量建边（逐条 best-effort；有冲突时返回 `409`）
- Auth：需要；**可能需要签名**
- Request：`links[]`（必填；每项同 `/link` 的 body）+ 可选 `confirm`

### 5.18 等价待审（/equiv/pending*）

> 目的：身份等价关系（EQUIV）走“待审 → 确认/拒绝”的流程，避免直接合并破坏数据。

- `GET /equiv/pending?limit=50`：列出待审对（只读）
- `POST /equiv/pending/add`：提交待审对（**可能需要签名**）
- `POST /equiv/pending/confirm`：确认待审对（**可能需要签名**）
- `POST /equiv/pending/remove`：移除待审对（**可能需要签名**）

`POST /equiv/pending/*` 请求体（`EqPairsBody`）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `pairs` | `[{src_id, dst_id, score?, reason?}]` | 是 | 待审对列表 |
| `weight` | `number` | 否 | confirm 时可传（用于写入边权重） |

示例：

```bash
curl -sS "http://127.0.0.1:8000/equiv/pending/add" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: t1" \
  -d '{
    "pairs": [{"src_id":"ent_a","dst_id":"ent_b","score":0.92,"reason":"same_face_cluster"}]
  }'
```

### 5.19 运行时热配置（/config/*）

> 目的：实验/调参，不建议在生产上“随意开放”。写操作可能需要签名。

- `/config/search/rerank`：向量/BM25/图/时间衰减的权重（GET/POST）
- `/config/graph`：图扩展参数（GET/POST）
- `/config/search/scoping`：默认 scope 与 fallback（GET/POST）
- `/config/search/ann`：默认 ANN 模态（GET/POST）
- `/config/search/modality_weights`：不同模态权重（GET/POST）

#### 5.19.0 配置总览与批量热更新（GET/PATCH `/config`）

GET 返回当前核心配置快照（已做敏感字段脱敏），并明确标注哪些路径支持热更新：

```json
{
  "core": { "...": "..." },
  "hot_update": {
    "paths": [
      { "path": "memory.search.rerank", "endpoint": "/config/search/rerank", "supported": true }
    ],
    "overrides": { "rerank": { "alpha_vector": 0.4 } },
    "effective": { "search": { "rerank": { "alpha_vector": 0.4 } } }
  },
  "read_only_paths": ["memory.llm", "memory.vector_store", "..."]
}
```

PATCH 仅允许更新 `hot_update.paths` 中标记为 `supported=true` 的字段：

```json
{
  "search": {
    "rerank": { "alpha_vector": 0.4, "beta_bm25": 0.3, "gamma_graph": 0.2, "delta_recency": 0.1 },
    "scoping": { "default_scope": "domain", "fallback_order": ["session","domain","user"] },
    "ann": { "default_modalities": ["text"] }
  },
  "graph": { "max_hops": 2, "neighbor_cap_per_seed": 8 },
  "vector_store": { "modality_weights": { "text": 1.0, "clip_image": 0.8 } }
}
```

说明：
- `vector_store.modality_weights` 仅在向量库实现支持时可用；否则返回 `modality_weights_not_supported`。
- 未包含的字段不会被修改；没有任何可更新字段时返回 `no_hot_update_fields`。
- `paths` 使用 YAML 结构路径（`memory.*`）标识热更新与只读配置。

#### 5.19.1 重排权重（GET/POST `/config/search/rerank`）

POST body（`RerankWeightsBody`，全字段可选，仅传你要覆盖的）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `alpha_vector` | `number` | 向量得分权重 |
| `beta_bm25` | `number` | BM25 权重 |
| `gamma_graph` | `number` | 图信号权重 |
| `delta_recency` | `number` | 时间衰减权重 |
| `user_boost` | `number` | user 维度 boost |
| `domain_boost` | `number` | domain 维度 boost |
| `session_boost` | `number` | session/run 维度 boost |

#### 5.19.2 图扩展参数（GET/POST `/config/graph`）

POST body（`GraphParamsBody`，全字段可选）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `rel_whitelist` | `string[]` | 允许扩展的关系类型白名单 |
| `max_hops` | `number` | 最大 hop |
| `neighbor_cap_per_seed` | `number` | 每个 seed 的邻居上限 |
| `restrict_to_user` | `boolean` | 是否限制在同 user scope |
| `restrict_to_domain` | `boolean` | 是否限制在同 domain scope |
| `allow_cross_user` | `boolean` | 是否允许跨 user |
| `allow_cross_domain` | `boolean` | 是否允许跨 domain |

#### 5.19.3 Scoping（GET/POST `/config/search/scoping`）

POST body（`ScopingParamsBody`，全字段可选）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `default_scope` | `string` | `session \| domain \| user` |
| `user_match_mode` | `string` | `any \| all` |
| `fallback_order` | `string[]` | scope 降级顺序（例如 `["session","domain","user"]`） |
| `require_user` | `boolean` | 是否强制要求传 user |

#### 5.19.4 ANN 默认模态（GET/POST `/config/search/ann`）

POST body（`AnnParamsBody`）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `default_modalities` | `string[]` | 默认 ANN 模态（例如 `["text","image"]`） |
| `default_all_modalities` | `boolean` | 省略列表时是否使用所有模态 |

#### 5.19.5 模态权重（GET/POST `/config/search/modality_weights`）

POST body（`ModalityWeightsBody`）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `weights` | `{[modality: string]: number}` | 模态权重映射（例如 `{"text":1.0,"image":0.5}`） |

### 5.20 管理接口（/admin/*）

> 这些接口用于运维与实验，不保证稳定；严禁对公网暴露。

- `POST /admin/ensure_collections`：确保 Qdrant collections 存在（**可能需要签名**）
- `POST /admin/run_ttl`：立即跑一次 TTL 清理（**可能需要签名**）
- `POST /admin/decay_edges`：衰减图边权重（注意：当前实现未做 auth 强制；应只在可信网络调用）

`POST /admin/ensure_collections` 补充说明：

- 该接口除了确保 collection 存在，还会检查 Qdrant `payload_schema`，并为缺失字段补建 payload index。
- 当前 payload index 补齐采用“受控并发建索引”策略；仅在显式执行 `ensure_collections()` 时生效，不会默认在每次服务启动时自动执行。
- 默认行为是保守模式：
  - `MEMORY_STARTUP_ENSURE_COLLECTIONS=false`
  - 也就是服务启动后不会自动触发 schema / index 补齐
- 显式启用方式有两种：
  - 手工调用 `POST /admin/ensure_collections`
  - 或在启动前设置环境变量 `MEMORY_STARTUP_ENSURE_COLLECTIONS=true`
- 启动时自动执行若被开启，还可通过以下环境变量控制：
  - `MEMORY_STARTUP_ENSURE_COLLECTIONS_TIMEOUT_S`：启动后台 ensure 的超时时间，默认 `120`
  - `MEMORY_QDRANT_PAYLOAD_INDEX_CONCURRENCY`：payload index 建索引并发度，默认 `4`
- 生产建议：
  - 默认保持 `MEMORY_STARTUP_ENSURE_COLLECTIONS=false`
  - 在 schema 变更、首次部署、或补索引场景下，由运维手工调用 `/admin/ensure_collections`
  - 避免把 schema migration 与每次服务重启强绑定

### 5.21 Graph-first（Typed TKG Graph）

#### 5.21.1 结构化事件搜索（POST `/graph/v1/search`）

- Purpose：图谱侧事件候选（更偏关键词/明确短语；非向量 ANN）
- Auth：需要（高成本端点）
- Request：
  - `query`（必填）
  - `topk`（默认 10；服务端会 clamp 到 `1..50`）
  - `source_id`（可选：限定在某个 segment/source）
  - `include_evidence`（默认 true）

- Response：
  - 形如 `{"query": "...", "items": [...]}`；
  - `items[]` 每项至少包含 `event_id/summary/score`（具体字段取决于底层 store 命中结构）；
  - 当 `include_evidence=true` 时，会把 `explain_event_evidence` 的 bundle 合并进 item（典型键：`event/entities/places/timeslices/evidences/utterances/knowledge`）。

#### 5.21.2 图写入（POST `/graph/v0/upsert`）

- Purpose：写入强类型 TKG 节点/边（segments/events/entities/knowledge/time_slices…）
- Auth：需要；**可能需要签名**
- Request：`GraphUpsertRequest`（服务端会强制注入 tenant_id，防止跨租户写入）

常用节点列表（非穷举）：
- `segments[]`：`MediaSegment`
- `utterances[]`：`UtteranceEvidence`
- `events[]`：`Event`
- `entities[]`：`Entity`（注意：`name` 可为空，例如 `face1` 这种未命名实体应写入 `cluster_label`/`id` 并允许后续 resolve/merge）
- `knowledge[]`：`Knowledge`
- `time_slices[]`：`TimeSlice`
- `edges[]`：`GraphEdge`

#### 5.21.3 Graph v0 只读查询

- `GET /graph/v0/segments`：按 `source_id/start/end/modality/limit` 过滤列出 segments  
- `GET /graph/v0/entities/resolve?name=...&type=PERSON&limit=...`：实体解析（name 模糊匹配）  
- `GET /graph/v0/entities/{entity_id}/timeline?limit=...`：实体事件时间线  
- `GET /graph/v0/entities/{entity_id}/evidences?subtype=...&source_id=...&limit=...`：实体证据  
- `GET /graph/v0/events?...`：事件列表（可按 `segment_id/entity_id/place_id/source_id/relation/layer/status` 过滤）  
- `GET /graph/v0/events/{event_id}`：事件详情  
- `GET /graph/v0/places?name=...&segment_id=...&covers_timeslice=...&limit=...`：地点列表（name 模糊匹配）  
- `GET /graph/v0/places/{place_id}`：地点详情  
- `GET /graph/v0/timeslices?...`：时间片列表（可按 kind / covers_* 过滤）  
- `GET /graph/v0/timeslices/range?start_iso=...&end_iso=...&kind=...&limit=...`：时间片范围检索  
- `GET /graph/v0/explain/event/{event_id}`：事件证据链解释（结构化返回 event/entities/places/timeslices/evidences/utterances/knowledge）  
- `GET /graph/v0/explain/first_meeting?me_id=...&other_id=...`：两实体首次相遇解释

#### 5.21.4 Graph v0 管理接口（危险）

- `POST /graph/v0/admin/ttl/cleanup`：TTL 清理（**可能需要签名**）
- `GET /graph/v0/admin/export_srot`：导出 SROT 视图（**可能需要签名**）
- `POST /graph/v0/admin/build_event_relations`：构建 NEXT_EVENT/CAUSES 等（**可能需要签名**）
- `POST /graph/v0/admin/build_timeslices`：基于 segments 构建 timeslices（**可能需要签名**）
- `POST /graph/v0/admin/build_cooccurs`：构建共现边（**可能需要签名**，`mode=timeslice|event`）
- `/graph/v0/admin/equiv/*`：pending/approve/reject（部分写操作可能需要签名）

> `build_cooccurs` Body 示例：`{"min_weight": 1.0, "mode": "event"}`  
> - `timeslice`：基于 TimeSlice 覆盖聚合（更贴近“同一时间窗口”）  
> - `event`：基于 Event 共现聚合（更贴近“同一事件”）  

---

### 5.22 语义记忆（Memory v1 / Beta）

> 说明：本节覆盖当前分支已实现的 `11` 个 `/memory/v1/*` 语义记忆相关端点（发现/解析/查询/清除）。  
> 对外开放建议：白名单或内网使用；大多数查询端点需要 `memory.read`，`/memory/v1/clear` 需要 `memory.clear`（或 `memory.admin`）。

> 通用约定（以当前 `modules/memory/api/server.py` 实现为准）：
> - `user_tokens` 未传时，多数查询端点会回退为 `["u:{tenant_id}"]`。
> - `time_range` 支持 `start/end`、`gte/lte`、`from/to`；值支持 ISO 时间字符串或 epoch 秒数字符串。
> - `debug=true` 时，部分端点会增加 `trace` 字段；`trace` 结构非稳定契约，建议仅用于诊断。
> - 高成本端点可能被熔断短路：返回 `503` 纯文本 `temporarily unavailable`，并带 `Retry-After`。
> - `POST /memory/v1/clear` 属于变更接口：当前强制要求签名校验，并按 tenant 串行执行。

#### 5.22.1 实体发现（GET `/memory/v1/entities`）

- Purpose：分页浏览实体概览（名称、类型、首次/最近提及时间、提及次数）
- Auth：需要 `memory.read`
- Query 参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `user_tokens` | `string[]` / `csv string` | 否 | 用户隔离 token；未传时使用 `u:{tenant}` |
| `type` | `string` | 否 | 实体类型过滤（查询参数名就是 `type`） |
| `query` | `string` | 否 | 名称模糊搜索 |
| `mentioned_since` | `string` | 否 | 最早提及时间下界（ISO） |
| `limit` | `int` | 否 | 每页条数，默认 `20`，服务端 clamp 到 `1..100` |
| `cursor` | `string` | 否 | 分页游标；接受 `c:<offset>` / `o:<offset>` / 纯数字 |
| `memory_domain` | `string` | 否 | 业务域过滤 |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `entities` | `array<object>` | 实体列表 |
| `entities[].id` | `string \| null` | 实体 ID |
| `entities[].name` | `string \| null` | 展示名（`name/manual_name/cluster_label` 之一） |
| `entities[].type` | `string \| null` | 实体类型 |
| `entities[].aliases` | `string[]` | 去重后的别名集合（来自 `name/manual_name/cluster_label`） |
| `entities[].first_mentioned` | `string \| null` | 首次提及时间（ISO） |
| `entities[].last_mentioned` | `string \| null` | 最近提及时间（ISO） |
| `entities[].mention_count` | `int` | 提及次数（空值回退为 `0`） |
| `total` | `int` | 总量（不受分页影响） |
| `has_more` | `bool` | 是否还有下一页 |
| `next_cursor` | `string` | 仅 `has_more=true` 时返回 |

#### 5.22.2 话题发现（GET `/memory/v1/topics`）

- Purpose：分页浏览话题概览（topic_path、事件数、最近提及状态）
- Auth：需要 `memory.read`
- Query 参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `user_tokens` | `string[]` / `csv string` | 否 | 用户隔离 token；未传时使用 `u:{tenant}` |
| `query` | `string` | 否 | `topic_path` 模糊搜索 |
| `parent_path` | `string` | 否 | 父路径过滤 |
| `min_events` | `int` | 否 | 最少事件数过滤 |
| `limit` | `int` | 否 | 每页条数，默认 `20`，服务端 clamp 到 `1..100` |
| `cursor` | `string` | 否 | 分页游标；接受 `c:<offset>` / `o:<offset>` / 纯数字 |
| `memory_domain` | `string` | 否 | 业务域过滤 |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `topics` | `array<object>` | 话题列表 |
| `topics[].topic_path` | `string \| null` | 话题路径 |
| `topics[].display_name` | `null` | 当前实现固定为 `null`（预留显示名） |
| `topics[].event_count` | `int` | 关联事件数 |
| `topics[].first_mentioned` | `string \| null` | 首次提及时间（ISO） |
| `topics[].last_mentioned` | `string \| null` | 最近提及时间（ISO） |
| `topics[].status` | `string` | 当前实现为 `ongoing` 或 `paused`（由最近提及时间判断） |
| `total` | `int` | 总量 |
| `has_more` | `bool` | 是否还有下一页 |
| `next_cursor` | `string` | 仅 `has_more=true` 时返回 |
| `status_thresholds` | `object` | 状态阈值配置回显 |
| `status_thresholds.ongoing_days` | `int` | ongoing 判断阈值天数 |
| `status_thresholds.paused_days` | `int` | paused 阈值天数（当前实现长期缺少明确 done 信号时仍返回 paused） |

#### 5.22.3 实体解析（POST `/memory/v1/resolve-entity`）

- Purpose：将实体名称解析为图谱实体 ID（含歧义候选）
- Auth：需要 `memory.read`
- Request Body：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `name` | `string` | 是 | 待解析实体名称 |
| `type` | `string` | 否 | 实体类型提示 |
| `user_tokens` | `string[]` | 否 | 当前实现会解析该字段，但 **未参与** resolver 过滤（保留字段） |
| `limit` | `int` | 否 | 候选上限，默认 `5`，服务端 clamp 到 `1..20` |
| `debug` | `bool` | 否 | 当前实现未输出 `trace`，保留字段 |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `found` | `bool` | 是否成功解析出主结果 |
| `resolved_entity` | `object \| null` | 主解析结果（取候选第一项） |
| `resolved_entity.id` | `string` | 实体 ID |
| `resolved_entity.name` | `string \| null` | 实体名称 |
| `resolved_entity.type` | `string \| null` | 实体类型 |
| `resolved_entity.confidence` | `number \| null` | 归一化置信度（由内部 score 映射） |
| `resolved_entity.match_source` | `string \| null` | `exact/alias/fuzzy` |
| `candidates` | `array<object>` | 判定为歧义时返回候选列表（通常为非空）；非歧义时通常省略该字段。空白 `name` 特例返回空数组 |

- 行为说明（当前实现）：
  - `name` 为空白：返回 `200` + `{"found": false, "resolved_entity": null, "candidates": []}`
  - 歧义判定条件包括：低置信度、Top1/Top2 差距过小、多个 exact/alias 命中

#### 5.22.4 状态属性词表（GET `/memory/v1/state/properties`）

- Purpose：返回状态记忆属性词表（供前端/ADK 构造状态查询与展示）
- Auth：需要 `memory.read`
- Query 参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `user_tokens` | `string[]` / `csv string` | 否 | 当前实现会解析该字段，但结果不参与过滤 |
| `limit` | `int` | 否 | 返回属性上限，默认 `50`，服务端 clamp 到 `1..200` |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `vocab_version` | `string \| null` | 词表版本号（来自 `state_properties.yaml`） |
| `properties` | `array<object>` | 属性列表 |
| `properties[].name` | `string \| null` | 属性名 |
| `properties[].description` | `string \| null` | 属性说明 |
| `properties[].value_type` | `string \| null` | 值类型 |
| `properties[].allowed_values` | `array \| null` | 可选值集合 |
| `properties[].allow_raw_value` | `bool` | 是否允许自由值 |

#### 5.22.5 主题时间线（POST `/memory/v1/topic-timeline`）

- Purpose：查询指定话题（或关键词）的事件时间线；优先图过滤，必要时回退 retrieval 候选 + 图查询
- Auth：需要 `memory.read`
- Request Body：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `topic` | `string` | 否 | 话题文本（会尝试 `normalize_topic_text()`） |
| `topic_id` | `string` | 否 | 明确的 topic_id |
| `topic_path` | `string` | 否 | 明确的 topic_path |
| `keywords` | `string[]` | 否 | 关键词；当未提供 topic/topic_id/topic_path 时可作为入口 |
| `user_tokens` | `string[]` | 否 | 用户隔离 token；未传时使用 `u:{tenant}` |
| `time_range` | `object` | 否 | 时间范围（支持 `start/end/gte/lte/from/to`） |
| `session_id` | `string` | 否 | 透传到 retrieval 的 `run_id`（仅 retrieval 分支使用） |
| `memory_domain` | `string` | 否 | 业务域过滤 |
| `limit` | `int` | 否 | 返回事件上限，默认 `50`，服务端 clamp 到 `1..SEARCH_TOPK_HARD_LIMIT` |
| `with_quotes` | `bool` | 否 | 若为 `true`，为每个时间线事件追加 `quotes`（调用 explain） |
| `with_entities` | `bool` | 否 | 若为 `true`，为每个时间线事件追加 `entities`（调用 explain） |
| `debug` | `bool` | 否 | 是否返回 trace |

- 核心校验与错误（当前实现）：
  - 至少提供一项：`topic / topic_id / topic_path / keywords`
  - 缺少核心条件时返回 `400`：
    - `{"code":"missing_core_requirements","missing":[...]}`
  - 高成本熔断短路：`503` 纯文本 `temporarily unavailable`
  - retrieval / 图查询超时：`504`，`detail="timeline_timeout"`

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `topic` | `string \| null` | 回显输入 topic（原始文本） |
| `topic_id` | `string \| null` | 归一化或显式 topic_id |
| `topic_path` | `string \| null` | 归一化或显式 topic_path |
| `status` | `string` | `ongoing / paused / done`（由时间线最近事件推导） |
| `timeline` | `array<object>` | 时间线事件列表 |
| `timeline[].event_id` | `string \| null` | 事件 ID |
| `timeline[].logical_event_id` | `string \| null` | 逻辑事件 ID |
| `timeline[].when` | `string \| null` | 事件时间（优先 `t_abs_start`，否则 `t_abs_end`） |
| `timeline[].summary` | `string` | 事件摘要（回退 `desc`） |
| `timeline[].confidence` | `number \| null` | `event_confidence` 或 `importance` |
| `timeline[].evidence_count` | `int \| null` | 证据数；若缺失回退 `source_turn_ids` 长度 |
| `timeline[].quotes` | `array<object>` | 仅 `with_quotes=true` 时存在；结构见 `5.22.7` 的 quote item |
| `timeline[].entities` | `array<object>` | 仅 `with_entities=true` 时存在；元素含 `id/name/type` |
| `total` | `int` | 时间线条目数（即 `timeline.length`） |
| `trace` | `object` | 仅 `debug=true` 时返回；常见字段：`source/retrieval_evidence/count/normalized_*` |

#### 5.22.6 实体画像（POST `/memory/v1/entity-profile`）

- Purpose：聚合实体 facts / relations / recent_events，并可选追加 quotes / states
- Auth：需要 `memory.read`
- Request Body：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `entity` | `string` | 否 | 实体名称（未给 `entity_id` 时会尝试 resolve） |
| `entity_id` | `string` | 否 | 明确实体 ID（优先） |
| `user_tokens` | `string[]` | 否 | 用户隔离 token；未传时使用 `u:{tenant}` |
| `memory_domain` | `string` | 否 | recent_events / quotes 路径的业务域过滤 |
| `facts_limit` | `int` | 否 | facts 上限，默认 `20`，clamp 到 `0..200` |
| `relations_limit` | `int` | 否 | relations 上限，默认 `20`，clamp 到 `0..200` |
| `events_limit` | `int` | 否 | recent_events 上限，默认 `20`，clamp 到 `0..200` |
| `include_quotes` | `bool` | 否 | 是否返回 `quotes`（默认 `false`） |
| `include_relations` | `bool` | 否 | 是否返回 `relations`（默认 `true`） |
| `include_events` | `bool` | 否 | 是否返回 `recent_events`（默认 `true`） |
| `include_states` | `bool` | 否 | 是否返回 `states`（默认 `false`） |
| `quotes_limit` | `int` | 否 | `quotes` 上限，默认 `20`，clamp 到 `0..200` |
| `debug` | `bool` | 否 | 是否返回 trace |

- 核心校验与错误（当前实现）：
  - 必须至少提供 `entity` 或 `entity_id`
  - 缺少核心条件时返回 `400`：`missing_core_requirements`
  - 高成本熔断短路：`503` 纯文本 `temporarily unavailable`

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `found` | `bool` | 是否找到/解析到实体 |
| `resolved_entity` | `object \| null` | 解析结果（若直接传 `entity_id` 且未 resolve，则为最小回显对象） |
| `entity` | `object \| null` | 画像主实体（含 `id/name/type/aliases`） |
| `facts` | `array<object>` | 来自 `graph_svc.entity_facts()` 的结果（透传） |
| `relations` | `array<object>` | 关系列表（当前统一封装为 `co_occurs_with` 推断关系） |
| `relations[].entity_id` | `string \| null` | 对端实体 ID |
| `relations[].name` | `string \| null` | 对端实体名 |
| `relations[].type` | `string \| null` | 对端实体类型 |
| `relations[].relation_type` | `string` | 当前固定 `co_occurs_with` |
| `relations[].relation_source` | `string` | 当前固定 `inferred` |
| `relations[].relation_semantics` | `string` | 中文解释文案（基于共同事件数） |
| `relations[].strength` | `int` | 强度（共同事件数） |
| `recent_events` | `array<object>` | 近期事件列表（字段：`event_id/summary/t_abs_start/t_abs_end`） |
| `quotes` | `array<object>` | 仅 `include_quotes=true` 且 `quotes_limit>0` 时返回 |
| `states` | `array<object>` | 仅 `include_states=true` 时返回（基于状态词表逐项查询当前状态） |
| `trace` | `object` | 仅 `debug=true` 时返回（计数与解析诊断） |

- 未命中行为（当前实现）：
  - 解析不到实体时返回：
    - `{"found": false, "entity": null, "facts": [], "relations": [], "recent_events": []}`
  - 注意：此分支不会返回 `resolved_entity` 与 `trace`

#### 5.22.7 原话引用（POST `/memory/v1/quotes`）

- Purpose：按实体和/或话题检索原话片段（UtteranceEvidence）；底层通过 explain bundle 提取 quote item
- Auth：需要 `memory.read`
- Request Body：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `entity` | `string` | 否 | 实体名称（会 resolve） |
| `entity_id` | `string` | 否 | 明确实体 ID（优先） |
| `topic` | `string` | 否 | 话题文本（会尝试归一化） |
| `topic_id` | `string` | 否 | 明确 topic_id |
| `topic_path` | `string` | 否 | 明确 topic_path |
| `user_tokens` | `string[]` | 否 | 用户隔离 token；未传时使用 `u:{tenant}` |
| `time_range` | `object` | 否 | 时间范围（支持 `start/end/gte/lte/from/to`） |
| `memory_domain` | `string` | 否 | 业务域过滤 |
| `limit` | `int` | 否 | 返回 quote 上限，默认 `50`，clamp 到 `1..SEARCH_TOPK_HARD_LIMIT` |
| `debug` | `bool` | 否 | 是否返回 trace |

- 核心校验与错误（当前实现）：
  - 必须至少提供一个入口：`entity/entity_id/topic/topic_id/topic_path`
  - 缺少核心条件时返回 `400`：`missing_core_requirements`
  - 高成本熔断短路：`503` 纯文本 `temporarily unavailable`
  - retrieval / 图查询超时：`504`，`detail="quotes_timeout"`

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `resolved_entity` | `object \| null` | 解析出的实体（若有） |
| `entity_id` | `string \| null` | 生效的实体 ID |
| `topic_id` | `string \| null` | 生效的 topic_id |
| `topic_path` | `string \| null` | 生效的 topic_path |
| `quotes` | `array<object>` | quote 列表（按 `when/t_media_start` 倒序） |
| `total` | `int` | quote 数量（即 `quotes.length`） |
| `candidates` | `array<object>` | 仅实体解析歧义时返回 |
| `trace` | `object` | 仅 `debug=true` 时返回 |

- `quotes[]` 元素字段（当前 `_quotes_from_bundle()` 实现）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `utterance_id` | `string` | 语句 ID |
| `text` | `string` | 原话文本（`raw_text/text`） |
| `event_id` | `string \| null` | 来源事件 ID |
| `when` | `string \| null` | 来源事件时间（优先 `t_abs_start`） |
| `t_media_start` | `number \| null` | 媒体片段起始时间 |
| `t_media_end` | `number \| null` | 媒体片段结束时间 |
| `speaker_id` | `string \| null` | 说话人实体 ID |
| `speaker_name` | `string \| null` | 说话人名称（由 `utterance_speakers + entities` 映射） |
| `speaker_track_id` | `string \| null` | 说话人轨道 ID |
| `topic_path` | `string \| null` | 来源事件 topic_path |

#### 5.22.8 实体关系（POST `/memory/v1/relations`）

- Purpose：查询实体与其他实体的共现关系（基于共同参与事件）
- Auth：需要 `memory.read`
- Request Body：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `entity` | `string` | 否 | 实体名称（会 resolve） |
| `entity_id` | `string` | 否 | 明确实体 ID（优先） |
| `relation_type` | `string` | 否 | 当前仅支持 `co_occurs_with` / `co-occurs-with`；其它值返回空结果 |
| `user_tokens` | `string[]` | 否 | 用户隔离 token；未传时使用 `u:{tenant}` |
| `time_range` | `object` | 否 | 时间范围过滤 |
| `memory_domain` | `string` | 否 | 当前 handler 接受但未下推到 `entity_relations_by_events()`（保留字段） |
| `limit` | `int` | 否 | 返回上限，默认 `50`，clamp 到 `1..SEARCH_TOPK_HARD_LIMIT` |
| `debug` | `bool` | 否 | 是否返回 trace |

- 核心校验与错误（当前实现）：
  - 必须提供 `entity` 或 `entity_id`
  - 缺少核心条件时返回 `400`：`missing_core_requirements`
  - 高成本熔断短路：`503` 纯文本 `temporarily unavailable`
  - 超时：`504`，`detail="relations_timeout"`

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `found` | `bool` | 是否存在可用的主实体 ID（不是“是否有关系数据”） |
| `resolved_entity` | `object \| null` | 解析出的实体（若有） |
| `entity_id` | `string \| null` | 主实体 ID |
| `relations` | `array<object>` | 关系结果列表 |
| `relations[].entity_id` | `string \| null` | 对端实体 ID |
| `relations[].name` | `string \| null` | 对端实体名 |
| `relations[].type` | `string \| null` | 对端实体类型 |
| `relations[].relation_type` | `string` | 当前固定 `co_occurs_with` |
| `relations[].relation_source` | `string` | 当前固定 `inferred` |
| `relations[].relation_semantics` | `string` | 中文解释文案 |
| `relations[].strength` | `int` | 共同事件数 |
| `relations[].first_mentioned` | `string \| null` | 最早共现时间 |
| `relations[].last_mentioned` | `string \| null` | 最近共现时间 |
| `relations[].evidence_event_ids` | `string[]` | 证据事件 ID 列表 |
| `total` | `int` | 关系条数 |
| `candidates` | `array<object>` | 仅实体解析歧义时返回 |
| `trace` | `object` | 仅 `debug=true` 时返回 |

- 特殊行为（当前实现）：
  - 实体未解析成功：`{"found": false, "entity_id": null, "relations": []}`
  - `relation_type` 非支持值：`{"found": true, "entity_id": "...", "relations": [], "total": 0}`

#### 5.22.9 时间间隔（POST `/memory/v1/time-since`）

- Purpose：查询某话题和/或某实体最近一次出现时间及距今天数
- Auth：需要 `memory.read`
- Request Body：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `topic` | `string` | 否 | 话题文本（会尝试归一化） |
| `topic_id` | `string` | 否 | 明确 topic_id |
| `topic_path` | `string` | 否 | 明确 topic_path |
| `entity` | `string` | 否 | 实体名称（会 resolve） |
| `entity_id` | `string` | 否 | 明确实体 ID |
| `user_tokens` | `string[]` | 否 | 用户隔离 token；未传时使用 `u:{tenant}` |
| `time_range` | `object` | 否 | 时间范围过滤 |
| `memory_domain` | `string` | 否 | 业务域过滤 |
| `limit` | `int` | 否 | 检索事件上限，默认 `50`，clamp 到 `1..SEARCH_TOPK_HARD_LIMIT` |
| `debug` | `bool` | 否 | 是否返回 trace |

- 核心校验与错误（当前实现）：
  - 至少提供一个入口：`topic/topic_id/topic_path/entity/entity_id`
  - 缺少核心条件时返回 `400`：`missing_core_requirements`
  - 高成本熔断短路：`503` 纯文本 `temporarily unavailable`
  - 超时：`504`，`detail="time_since_timeout"`

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `resolved_entity` | `object \| null` | 解析出的实体（若有） |
| `resolved_topic` | `object \| null` | 解析/归一化出的话题信息（若有） |
| `resolved_topic.topic_path` | `string \| null` | 解析 topic_path |
| `resolved_topic.topic_id` | `string \| null` | 解析 topic_id |
| `resolved_topic.confidence` | `number \| null` | 显式 topic 时为 `1.0`；normalizer 路径当前为 `null` |
| `resolved_topic.source` | `string \| null` | `explicit` 或 `normalizer` |
| `topic_id` | `string \| null` | 生效 topic_id |
| `topic_path` | `string \| null` | 生效 topic_path |
| `entity_id` | `string \| null` | 生效 entity_id |
| `last_mentioned` | `string \| null` | 最近命中事件时间（ISO） |
| `days_ago` | `number \| null` | 距今天数（浮点） |
| `summary` | `string \| null` | 最近命中事件摘要 |
| `candidates` | `array<object>` | 仅实体解析歧义时返回 |
| `trace` | `object` | 仅 `debug=true` 时返回（常见字段：`source/events_count/retrieval_evidence`） |

- 行为说明（当前实现）：
  - 当同时提供实体与话题条件时，采用 **AND 语义**：先取话题事件集，再与实体事件集做交集。
  - 无命中事件时不会返回 `found=false`；而是 `last_mentioned/days_ago/summary` 均为 `null`。

#### 5.22.10 事件证据链解释（POST `/memory/v1/explain`）

- Purpose：给定明确 `event_id`，返回该事件的结构化证据链（事件本体、证据、原话、关联知识等），用于 ADK 溯源解释和前端详情展开
- Auth：需要 `memory.read`
- Request Body：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `event_id` | `string` | 是 | 事件 ID（逻辑上要求非空字符串；Pydantic 层要求字段存在） |
| `user_tokens` | `array<string>` | 否 | 可选用户作用域过滤；未提供时服务端会按 `tenant_id` 派生稳定值（`u:{tenant_id}`）用于事件级过滤 |
| `memory_domain` | `string` | 否 | 可选 memory domain 过滤（事件级过滤） |
| `debug` | `bool` | 否 | 是否返回 trace（默认 `false`） |

> 当前实现为确定性图遍历接口，不支持 `max_evidence`、`include_knowledge` 等裁剪参数（如需裁剪请在调用方处理）。
> 当前作用域过滤在事件根节点生效（`Event` 级 `user_tokens/memory_domain`）；命中事件后返回其证据链。

> 本端点为轻量级图遍历接口，当前实现不经过高成本熔断（不调用 `_gate_high_cost(...)`）。

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `found` | `bool` | 是否找到事件（依据 `event` 是否存在） |
| `event_id` | `string \| null` | 回显请求 ID；若找到则优先使用 `event.id` |
| `event` | `object \| null` | 事件本体（explain bundle 透传） |
| `entities` | `array<object>` | 关联实体列表（透传） |
| `places` | `array<object>` | 关联地点列表（透传） |
| `timeslices` | `array<object>` | 关联时间片列表（透传） |
| `evidences` | `array<object>` | 证据节点列表（透传） |
| `utterances` | `array<object>` | 原话列表（透传） |
| `utterance_speakers` | `array<object>` | utterance 与 speaker 的映射关系（透传） |
| `knowledge` | `array<object>` | 关联知识节点列表（透传） |
| `trace` | `object` | 仅 `debug=true` 时返回（当前仅 `{"source":"graph_svc.explain_event_evidence"}`） |

- 未命中 / 空输入行为（当前实现）：
  - `event_id` 为空白字符串：返回 `200`，`found=false`，`event_id=null`，其余字段为空结构。
  - `event_id` 不存在：返回 `200`，`found=false`，`event_id` 回显原值，`event=null`，其余字段为空数组。

> 说明：该接口不负责自然语言事件解析（例如“上周聊的那件事”）。自然语言到 `event_id` 的解析建议放在 Agentic ADK 层。

#### 5.22.11 清除当前租户记忆（POST `/memory/v1/clear`）

- Purpose：按当前请求上下文中的 tenant 清除记忆数据，覆盖向量库、Neo4j 图数据与 ingest job 元数据；默认先 dry run 预估。
- Auth：需要 `memory.clear` 或 `memory.admin`；**当前实现固定要求签名**
- Request Body：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `scope` | `string` | 否 | 当前仅支持 `"tenant"`；传 `"apikey"` 会返回 `400 scope_not_supported_yet` |
| `api_key_id` | `string \| null` | 否 | 预留给 Phase 2；当前不会驱动按 key 粒度删除 |
| `confirm` | `bool` | 否 | 默认 `false`；`false` 表示 dry run，仅返回预计删除数量 |
| `reason` | `string` | 是 | 审计必填；空白值返回 `400 reason_required` |

- 行为说明（当前实现）：
  - 直连 Memory 服务时路径为 `POST /memory/v1/clear`；若经 SaaS 网关对外暴露，通常为 `POST /api/v1/memory/v1/clear`。
  - 租户以服务端鉴权上下文为准，不从 body 中接收 tenant 参数。
  - `confirm=false` 时不会执行删除，返回 `dry_run=true` 与各存储层预估数量。
  - `confirm=true` 时执行真实删除；当前顺序为 vectors → ingest_jobs → graph。
  - 同一 tenant 同时只能有一个 clear 在执行中；并发请求返回 `409 tenant_clear_in_progress`。
  - 返回 `status="partial_failure"` 表示至少一个存储层的 count/delete 失败，但其它存储层可能已经成功。
  - Neo4j 清理同时覆盖两类数据：
    - 正常带 `tenant_id` 的图节点；
    - 历史 legacy `MemoryNode.tenant_id IS NULL` 节点，此时会通过向量 payload 中的业务 `entry.id` 回查并删除。

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `tenant_id` | `string` | 实际生效的 tenant |
| `scope` | `string` | 当前固定返回 `tenant` |
| `api_key_id` | `string \| null` | 从请求头/JWT `sub` 推导出的 api key 标识（若存在） |
| `dry_run` | `bool` | 是否为预估模式 |
| `status` | `string` | `completed` 或 `partial_failure` |
| `estimated_vectors` | `int` | 预计删除的向量数 |
| `estimated_graph_nodes` | `int` | 预计删除的图节点数（含 legacy `MemoryNode`） |
| `estimated_ingest_jobs` | `int` | 预计删除的 ingest job 记录数 |
| `cleared_vectors` | `int` | 实际删除的向量数；dry run 时为 `0` |
| `cleared_graph_nodes` | `int` | 实际删除的图节点数；dry run 时为 `0` |
| `cleared_ingest_jobs` | `int` | 实际删除的 ingest job 记录数；dry run 时为 `0` |
| `warnings` | `string[]` | best-effort 告警列表 |
| `stores` | `object` | 按存储层展开的执行结果 |
| `stores.<name>.status` | `string` | `estimated` / `cleared` / `error` |
| `stores.<name>.count` | `int` | 该存储层的计数结果 |
| `stores.<name>.detail` | `string \| null` | 失败详情（若有） |

- 示例：dry run（下例省略签名，仅适用于未启用签名校验的开发环境）

```bash
curl -sS "http://127.0.0.1:8000/memory/v1/clear" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: t1" \
  -H "Authorization: Bearer <token>" \
  -d '{
    "scope": "tenant",
    "reason": "preview user initiated clear"
  }'
```

```json
{
  "tenant_id": "t1",
  "scope": "tenant",
  "api_key_id": "key_123",
  "dry_run": true,
  "status": "completed",
  "estimated_vectors": 42,
  "estimated_graph_nodes": 17,
  "estimated_ingest_jobs": 3,
  "cleared_vectors": 0,
  "cleared_graph_nodes": 0,
  "cleared_ingest_jobs": 0,
  "warnings": [],
  "stores": {
    "vectors": { "status": "estimated", "count": 42, "detail": null },
    "ingest_jobs": { "status": "estimated", "count": 3, "detail": null },
    "graph": { "status": "estimated", "count": 17, "detail": null }
  }
}
```

- 示例：真实执行（下例同样省略签名；生产环境需补 `X-Signature-*` 头）

```bash
curl -sS "http://127.0.0.1:8000/memory/v1/clear" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: t1" \
  -H "Authorization: Bearer <token>" \
  -d '{
    "scope": "tenant",
    "confirm": true,
    "reason": "user requested full memory wipe"
  }'
```

- 常见错误（当前实现）：
  - `400 reason_required`
  - `400 scope_not_supported_yet`
  - `403 insufficient_scope`
  - `409 tenant_clear_in_progress`
  - `401 unauthorized`（tenant 解析失败）

---

### 5.23 状态记忆（Phase 3 / Beta）

> 说明：以下接口为 Phase 3 的最小查询面，用于验证 **State 更新链** 是否可查询。  
> 稳定性：Beta；对外需白名单或内网使用。
>
> 通用约定（以当前 `modules/memory/api/server.py` 实现为准）：
> - 所有端点均从请求头上下文获取 `tenant_id`（不在 body 中显式传入）。
> - `subject_id` 为实体 ID（当前接口不支持实体名称；语义解析建议放在 ADK 层）。
> - `property` 为状态属性 canonical key（建议先通过 `GET /memory/v1/state/properties` 做属性映射）。
> - `changes/what-changed/time-since` 的 `start_iso/end_iso` 当前通过 `_parse_iso_datetime()` 解析；解析失败时不会报错，而是按 `null` 处理（即忽略该边界）。
> - `State` / `PendingState` 节点返回体为图节点属性透传：字段可能随写入链版本扩展。文档表格列出“当前实现常见字段”和服务端显式保证的字段转换行为。

#### 5.23.1 当前状态（POST `/memory/state/current`）

- Purpose：获取某个实体的 **当前状态**（CURRENT 指针）
- Auth：需要 `memory.read`
- Request：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `subject_id` | `string` | 是 | 实体 ID |
| `property` | `string` | 是 | 状态属性名（如 `job_status`） |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `item` | `object` | 当前状态项（`State` 节点属性透传） |
| `item.id` | `string \| null` | 状态节点 ID |
| `item.subject_id` | `string \| null` | 实体 ID |
| `item.property` | `string \| null` | 状态属性 canonical key |
| `item.value` | `string \| null` | 归一化状态值 |
| `item.raw_value` | `any` | 原始值（若写入链有提供） |
| `item.confidence` | `number \| null` | 提取置信度（若有） |
| `item.valid_from` | `string \| null` | 生效起点（服务端显式转 ISO） |
| `item.valid_to` | `string \| null` | 生效终点（服务端显式转 ISO） |
| `item.last_seen_at` | `string \| null` | 最近观测时间（服务端显式转 ISO） |
| `item.source_event_id` | `string \| null` | 来源事件 ID（若有） |
| `item.extractor_version` | `string \| null` | 写入抽取器版本（若有） |
| `item.status` | `string \| null` | 状态写入状态（若有） |
| `item.user_id` | `string \| array \| null` | 用户标识（写入链透传） |
| `item.memory_domain` | `string \| null` | 业务域（写入链透传） |

- Errors（当前实现）：
  - `404 state_not_found`：未找到当前状态

- 示例：
```json
{
  "item": {
    "id": "state-1",
    "subject_id": "entity-123",
    "property": "job_status",
    "value": "employed",
    "valid_from": "2026-01-01T10:00:00Z",
    "valid_to": null
  }
}
```

#### 5.23.2 指定时间的状态（POST `/memory/state/at_time`）

- Purpose：获取某个时间点的状态快照
- Auth：需要 `memory.read`
- Request：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `subject_id` | `string` | 是 | 实体 ID |
| `property` | `string` | 是 | 状态属性名 |
| `t_iso` | `string` | 是 | ISO 时间（支持 `Z`） |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `item` | `object` | 指定时刻命中的状态项（结构与 `5.23.1` 的 `item` 同构） |

- Errors：
  - `400 invalid_time`：时间格式错误
  - `404 state_not_found`：该时间点无命中状态

#### 5.23.3 状态变化序列（POST `/memory/state/changes`）

- Purpose：查询某个时间范围内的状态变化序列（what‑changed）
- Auth：需要 `memory.read`
- Request：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `subject_id` | `string` | 是 | 实体 ID |
| `property` | `string` | 是 | 状态属性名 |
| `start_iso` | `string \| null` | 否 | 起始时间 |
| `end_iso` | `string \| null` | 否 | 结束时间 |
| `limit` | `int` | 否 | 默认 `200`（当前未显式 clamp） |
| `order` | `string` | 否 | `asc/desc`（当前实现：以 `desc` 开头则降序，否则按升序处理） |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `items` | `array<object>` | 状态变更序列（`State` 节点属性透传） |
| `items[].id` | `string \| null` | 状态节点 ID |
| `items[].subject_id` | `string \| null` | 实体 ID |
| `items[].property` | `string \| null` | 状态属性 canonical key |
| `items[].value` | `string \| null` | 归一化状态值 |
| `items[].raw_value` | `any` | 原始值（若有） |
| `items[].confidence` | `number \| null` | 提取置信度（若有） |
| `items[].valid_from` | `string \| null` | 生效起点（服务端显式转 ISO） |
| `items[].valid_to` | `string \| null` | 生效终点（服务端显式转 ISO） |
| `items[].last_seen_at` | `string \| null` | 最近观测时间（服务端显式转 ISO） |
| `items[].source_event_id` | `string \| null` | 来源事件 ID（若有） |
| `items[].status` | `string \| null` | 写入状态（若有） |
| `items[].memory_domain` | `string \| null` | 业务域（若有） |

- 行为说明（当前实现）：
  - 无命中时返回 `200` + `{"items": []}`
  - `start_iso/end_iso` 解析失败时按 `null` 处理（不报错）

#### 5.23.3.1 what‑changed（POST `/memory/state/what-changed`）

- Purpose：`/memory/state/changes` 的语义别名（更贴合“发生了什么变化”）
- Auth：需要 `memory.read`
- Request：与 `/memory/state/changes` 相同
- Response：与 `/memory/state/changes` 相同（`{"items": [...]}`）
- 行为说明：与 `/memory/state/changes` 相同（包含空结果 / 时间解析容错）

#### 5.23.3.2 time‑since（POST `/memory/state/time-since`）

- Purpose：返回最近一次状态变更距今时间
- Auth：需要 `memory.read`
- Request：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `subject_id` | `string` | 是 | 实体 ID |
| `property` | `string` | 是 | 状态属性名 |
| `start_iso` | `string \| null` | 否 | 时间范围起点 |
| `end_iso` | `string \| null` | 否 | 时间范围终点 |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `subject_id` | `string` | 实体 ID（回显请求值） |
| `property` | `string` | 状态属性名（回显请求值） |
| `last_changed_at` | `string \| null` | 最近一次变更的 `valid_from`（ISO） |
| `value` | `string \| null` | 最近一次状态值 |
| `seconds_ago` | `int \| null` | 距今秒数（按服务端当前时间计算） |

- Errors（当前实现）：
  - `404 state_not_found`：指定范围内无任何状态变更

- 行为说明（当前实现）：
  - 内部通过 `/changes` 等价查询（`limit=1, order=desc`）取最近一条
  - `start_iso/end_iso` 解析失败时按 `null` 处理（不报错）

#### 5.23.4 Pending 状态列表（POST `/memory/state/pending/list`）

- Purpose：列出待确认的 PendingState（低置信度或乱序写入）
- Auth：需要 `memory.admin`
- Request：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `subject_id` | `string \| null` | 否 | 过滤某实体 |
| `property` | `string \| null` | 否 | 过滤某状态属性 |
| `status` | `string \| null` | 否 | `pending/approved/rejected` |
| `limit` | `int` | 否 | 默认 `200`（当前未显式 clamp） |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `items` | `array<object>` | `PendingState` 列表（节点属性透传） |
| `items[].id` | `string \| null` | PendingState ID |
| `items[].subject_id` | `string \| null` | 实体 ID |
| `items[].property` | `string \| null` | 状态属性 canonical key |
| `items[].value` | `string \| null` | 候选状态值 |
| `items[].raw_value` | `any` | 原始值（若有） |
| `items[].confidence` | `number \| null` | 提取置信度（若有） |
| `items[].valid_from` | `string \| null` | 建议生效时间（服务端显式转 ISO） |
| `items[].status` | `string \| null` | `pending/approved/rejected` |
| `items[].pending_reason` | `string \| null` | 待审核原因（如 `out_of_order`） |
| `items[].source_event_id` | `string \| null` | 来源事件 ID（若有） |
| `items[].extractor_version` | `string \| null` | 抽取器版本（若有） |
| `items[].user_id` | `string \| array \| null` | 用户标识（若有） |
| `items[].memory_domain` | `string \| null` | 业务域（若有） |
| `items[].resolution_note` | `string \| null` | 审批备注（已处理项可能存在） |
| `items[].resolved_at` | `string \| any \| null` | 审批时间（当前未显式 ISO 转换，序列化行为依赖驱动/框架） |

- 行为说明（当前实现）：
  - 无命中时返回 `200` + `{"items": []}`

#### 5.23.5 Pending 确认（POST `/memory/state/pending/approve`）

- Purpose：人工确认某条 PendingState；默认尝试写入主状态链（乱序除外）
- Auth：需要 `memory.admin`
- Request：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `pending_id` | `string` | 是 | PendingState ID |
| `apply` | `boolean` | 否 | 是否尝试写入主链（默认 true） |
| `note` | `string \| null` | 否 | 备注 |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `pending` | `object` | 更新状态后的 `PendingState`（节点属性透传） |
| `applied` | `bool` | 是否成功尝试写入主状态链 |
| `apply_result` | `object \| null` | 仅执行主链写入时可能返回；透传 `apply_state_update()` 结果 |
| `apply_result.status` | `string \| null` | 常见值：`created/updated/touched/pending/error` |
| `apply_result.applied` | `bool \| null` | 主链写入是否生效 |
| `apply_result.state_id` | `string \| null` | 生成/触达的状态 ID（若有） |
| `apply_result.previous_state_id` | `string \| null` | 被替换的旧状态 ID（若有） |
| `apply_result.pending_id` | `string \| null` | 转入 pending 时的 ID（若有） |
| `apply_result.reason` | `string \| null` | pending 原因（若有） |
| `apply_result.error` | `string \| null` | 错误信息（若有） |

- Errors（当前实现）：
  - `404 pending_state_not_found`：指定 `pending_id` 不存在

#### 5.23.6 Pending 作废（POST `/memory/state/pending/reject`）

- Purpose：拒绝/作废 PendingState（不进入主链）
- Auth：需要 `memory.admin`
- Request：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `pending_id` | `string` | 是 | PendingState ID |
| `note` | `string \| null` | 否 | 备注 |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `pending` | `object` | 更新状态后的 `PendingState`（节点属性透传；通常 `status=rejected`） |

- Errors（当前实现）：
  - `404 pending_state_not_found`：指定 `pending_id` 不存在

---

### 5.24 Agentic 语义路由（Memory Agentic / Beta）

> 说明：本节为 Layer 2 单工具路由入口。  
> 设计边界：`/memory/agentic/query` 只做“选 1 个工具并执行”，不生成自然语言答案。

#### 5.24.1 工具定义导出（GET `/memory/agentic/tools`）

- Purpose：导出工具 schema，供外部 Agent/网关注册 function tools
- Auth：需要 `memory.read`
- Query 参数：

| 参数 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `format` | `string` | 否 | `openai`（默认）或 `mcp` |
| `tool_whitelist` | `string[]` | 否 | 指定要导出的工具名列表（重复 query key 形式） |
| `include_disabled_default` | `bool` | 否 | 未传 `tool_whitelist` 时，是否包含默认禁用工具 |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `format` | `string` | 实际导出格式（`openai/mcp`） |
| `tool_names` | `string[]` | 工具名列表（按返回顺序） |
| `tools` | `array<object>` | 工具定义（OpenAI 或 MCP 结构） |
| `count` | `int` | 工具数量 |

- Errors（当前实现）：
  - `400 invalid_tools_format`
  - `400 empty_tool_whitelist`
  - `400 unknown_tools:<name1,name2,...>`

#### 5.24.2 直接执行工具（POST `/memory/agentic/execute`）

- Purpose：执行指定工具（不做语义路由）
- Auth：需要 `memory.read`
- Request Body：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `tool_name` | `string` | 是 | 要执行的工具名 |
| `args` | `object` | 否 | 工具参数（默认 `{}`） |
| `include_debug` | `bool` | 否 | 是否在 `result` 中包含 `debug` |
| `request_id` | `string` | 否 | 请求追踪 ID（未传时服务端按请求头推导） |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `tool_used` | `string` | 实际执行工具名（回显） |
| `tool_args` | `object` | 生效参数（通过 schema 校验后的参数） |
| `result` | `object` | `ToolResult`（四字段；`include_debug=true` 时追加 `debug`） |
| `meta.router_mode` | `string` | 固定 `direct_execute_v1` |
| `meta.request_id` | `string \| null` | 请求 ID |
| `meta.latency_ms` | `int` | 总耗时毫秒 |
| `meta.tool_found` | `bool` | 工具是否存在于当前定义 |

- 参数校验错误（当前实现）：
  - `400 missing_tool_name`
  - `400 tool_args_must_be_object`
  - `400 unknown_tool_arg:<arg_name>`
  - `400 missing_required_args:<field1,field2,...>`

- 工具不存在（当前实现）：
  - 返回 `200` + `result.matched=false`，`message="unknown tool: <tool_name>"`

#### 5.24.3 自然语言单工具路由（POST `/memory/agentic/query`）

- Purpose：自然语言输入 -> LLM 选 1 个工具 -> 执行工具 -> 返回结构化结果
- Auth：需要 `memory.read`
- Request Body：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `query` | `string` | 是 | 用户自然语言问题 |
| `tool_whitelist` | `string[]` | 否 | 限制可路由工具集合；未传时使用默认核心工具集 |
| `include_debug` | `bool` | 否 | 是否输出路由调试元信息 |
| `request_id` | `string` | 否 | 请求追踪 ID |

- Response（字段）：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `tool_used` | `string \| null` | 被路由并执行的工具名（无 tool_call 时为 `null`） |
| `tool_args` | `object` | 实际执行参数（schema 校验后） |
| `result` | `object` | `ToolResult`（四字段；`include_debug=true` 时追加 `debug`） |
| `meta.router_mode` | `string` | 固定 `single_tool_v1` |
| `meta.request_id` | `string \| null` | 请求 ID |
| `meta.latency_ms` | `int` | 总耗时毫秒 |
| `meta.provider` | `string \| null` | 路由模型 provider（如 `openrouter/openai/sglang`） |
| `meta.model` | `string \| null` | 路由模型名 |
| `meta.finish_reason` | `string \| null` | LLM 返回 finish_reason |
| `meta.has_tool_call` | `bool` | 本次是否产生 tool_call |
| `meta.tool_whitelist` | `string[]` | 仅 `include_debug=true` 时返回 |
| `meta.selected_tool` | `string \| null` | 仅 `include_debug=true` 时返回 |
| `meta.tool_call_id` | `string \| null` | 仅 `include_debug=true` 时返回 |
| `meta.tool_args_raw` | `string \| null` | 仅 `include_debug=true` 时返回 |
| `meta.tool_args_invalid` | `bool` | 仅 `include_debug=true` 时返回 |

- 关键行为（当前实现）：
  - 无工具调用：返回 `200`，`result.matched=false`，`message="未识别到可执行的记忆工具"`
  - Router 选中未知工具：返回 `200`，`message="router_selected_unknown_tool"`
  - Router 返回无效参数：返回 `200`，`message="router_returned_invalid_tool_args"`
  - 路由模型选择优先级：`memory.llm.agentic_router`（`modules/memory/config/memory.config.yaml`） -> `memory.llm.text` 回退；环境变量 `MEMORY_AGENTIC_ROUTER_PROVIDER/MEMORY_AGENTIC_ROUTER_MODEL/MEMORY_AGENTIC_ROUTER_BASE_URL` 可覆盖
  - `query` 空白：返回 `400 missing_query`
  - Router 不可用（未配置可用模型凭据或调用失败）：返回 `503 agentic_router_unavailable`

---

### 5.18 Agent SDK 专用（Agent Integration）

> 目的：对 Agent/业务方只暴露“会话写入/会话检索”，屏蔽底层 `/write` 与 `/graph/*` 的细节。

#### 5.18.1 会话提交（POST `/ingest/dialog/v1`）

- Purpose：提交一段对话 turns，创建 ingest job（外部队列消费时需由 worker 触发执行）
- Auth：需要；属于写接口，**可能需要签名**（见 `auth.signing.required`）
- Request（body：`IngestDialogBody`）：

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `session_id` | `string` | 是 | - | 会话稳定 ID（幂等/去重作用域；建议每个对话固定不变） |
| `user_tokens` | `string[]` | 是 | - | 用户身份 token 列表（不能为空） |
| `memory_domain` | `string` | 否 | `dialog` | 业务域（同 user 下的分类隔离） |
| `turns` | `object[]` | 是 | - | turn 列表（见下方 Turn Schema） |
| `commit_id` | `string \| null` | 否 | `null` | 幂等键（同 `session_id` 下重复提交会返回同一个 `job_id`） |
| `cursor` | `{base_turn_id?: string\|null} \| null` | 否 | `null` | 游标对齐（增量场景建议填“上次已提交的最后一个 turn_id”） |
| `client_meta` | `object \| null` | 否 | `null` | 客户端控制参数/元信息（含 `overwrite_existing/llm_mode/llm_provider/llm_model/llm_api_key/llm_base_url`） |
| `llm_policy` | `string` | 否 | `require` | LLM 策略：`require` 表示缺 LLM 则 job 失败/重试 |

Turn Schema（最小可用）：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `turn_id` | `string` | 强烈建议 | turn 稳定定位符（用于证据对齐/解释链） |
| `text` / `content` | `string` | 是 | 原话文本（二选一；必须“无损”） |
| `role` / `speaker` | `string` | 强烈建议 | 推荐 `user/assistant/tool/system` |
| `timestamp_iso` | `string` | 否 | ISO8601（用于时序能力） |

约束建议（务实版）：
- `turns` 不能是空数组；且每个 turn 必须有 `text/content`（否则会被清洗掉，可能导致 job 失败）。

示例：
```bash
curl -sS "http://127.0.0.1:8000/ingest/dialog/v1" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: t1" \
  -d '{
    "session_id": "sess-1",
    "user_tokens": ["u:1"],
    "memory_domain": "dialog",
    "turns": [
      {"turn_id":"t0001","role":"user","text":"hi"},
      {"turn_id":"t0002","role":"assistant","text":"hello"}
    ],
    "commit_id": "c1",
    "cursor": {"base_turn_id": null}
  }'
```

#### 5.18.2 任务状态（GET `/ingest/jobs/{job_id}`）

- Purpose：查询 ingest job 状态、失败原因与重试信息
- Auth：需要
- Path：
  - `job_id`：`POST /ingest/dialog/v1` 返回的 `job_id`
- Response（示例）：

```json
{
  "job_id": "job_123",
  "session_id": "sess-1",
  "status": "STAGE3_RUNNING",
  "attempts": {"stage2": 1, "stage3": 0},
  "next_retry_at": null,
  "last_error": null,
  "metrics": {"archived_turns": 12, "kept_turns": 10, "graph_nodes_written": 0, "vector_points_written": 0}
}
```

Status 枚举（当前实现）：`RECEIVED`, `STAGE2_RUNNING`, `STAGE2_FAILED`, `STAGE3_RUNNING`, `STAGE3_FAILED`, `PAUSED`, `COMPLETED`。

#### 5.18.3 会话检索（POST `/retrieval/dialog/v2`）

- Purpose：面向对话场景的检索入口（同步返回证据；可选托管式 `with_answer`）
- Auth：需要（高成本端点；可能 `503/504`）
- Request（body：`RetrievalDialogBody`）：

| 字段 | 类型 | 必填 | 默认 | 说明 |
| --- | --- | --- | --- | --- |
| `query` | `string` | 是 | - | 用户当前问题 |
| `user_tokens` | `string[]` | 是 | - | 用户身份 token 列表 |
| `memory_domain` | `string` | 否 | `dialog` | 业务域 |
| `run_id` | `string \| null` | 否 | `null` | 会话/任务 ID（用于 session 级隔离与归因） |
| `strategy` | `string` | 否 | `dialog_v2` | 检索策略标识 |
| `topk` | `number` | 否 | `30` | 召回证据数量 |
| `debug` | `boolean` | 否 | `false` | 返回更多调试字段（不保证稳定） |
| `with_answer` | `boolean` | 否 | `false` | 若启用，服务端会额外调用托管 LLM 生成 `answer`（可能需要额外权限/开关） |
| `task` | `string` | 否 | `GENERAL` | 任务标签（用于策略/日志） |
| `llm_policy` | `string` | 否 | `best_effort` | LLM 策略（仅影响 `with_answer` 等路径） |
| `backend` | `string` | 否 | `tkg` | 后端：`tkg` 等 |
| `tkg_explain` | `boolean` | 否 | `true` | 是否返回/生成图谱解释链（若后端支持） |
| `entity_hints` | `string[] \| null` | 否 | `null` | 实体提示（可用于提升召回/对齐） |
| `time_hints` | `object \| null` | 否 | `null` | 时间提示（例如 `{"gte":"2025-01-01","lte":"2025-01-02"}`） |
| `candidate_k` | `number \| null` | 否 | `50` | 候选 union 大小 |
| `seed_topn` | `number \| null` | 否 | `15` | explain / QA 的前置种子数 |
| `e_vec_oversample` | `number \| null` | 否 | `3` | utterance route oversample 倍数 |
| `graph_cap` | `number \| null` | 否 | `5` | explain 图扩展参与上限 |
| `rrf_k` | `number \| null` | 否 | `90` | RRF 融合常数 |
| `qa_evidence_cap_l2` | `number \| null` | 否 | `12` | QA 二级证据上限 |
| `qa_evidence_cap_l4` | `number \| null` | 否 | `12` | QA 四级证据上限 |
| `enable_event_route` | `boolean \| null` | 否 | `true` | 是否启用 event vec 路由 |
| `enable_evidence_route` | `boolean \| null` | 否 | `true` | 是否启用 utterance vec 路由 |
| `enable_knowledge_route` | `boolean \| null` | 否 | `true` | 是否启用 fact vec 路由 |
| `enable_entity_route` | `boolean \| null` | 否 | `true` | 是否启用 entity route |
| `enable_time_route` | `boolean \| null` | 否 | `true` | 是否启用 time route |
| `dialog_v2_weights` | `object \| null` | 否 | `null` | 覆盖路由融合权重 |
| `dialog_v2_reranker` | `object \| null` | 否 | `null` | 覆盖 reranker 配置 |
| `dialog_v2_test_ablation` | `object \| null` | 否 | `null` | 实验消融配置（仅 benchmark/实验使用） |

- Response：返回 `usage` 字段（请求级聚合回执），`debug=true` 时可能附带 `usage.details`。
- 若 `debug=true`，还可能返回 `evaluation_evidence`、`debug.plan.route_toggles`、`debug.plan.reranker`、`debug.candidate_details` 等实验调试字段；这些字段不属于稳定契约。

示例：
```bash
curl -sS "http://127.0.0.1:8000/retrieval/dialog/v2" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: t1" \
  -d '{
    "query": "我什么时候开会？",
    "user_tokens": ["u:1"],
    "memory_domain": "dialog",
    "run_id": "sess-1",
    "topk": 10,
    "with_answer": false,
    "backend": "tkg"
  }'
```

## 6. 错误码与重试

| HTTP | 含义 | 你应该怎么做 |
| --- | --- | --- |
| 400 | 参数/缺 header | 修参数；开发环境缺 `X-Tenant-ID` 直接补上 |
| 401 | 鉴权/签名失败 | 检查 token、tenant、签名 ts/secret、时钟偏移 |
| 402 | 配额超限 | 降低请求频率/缩小 topk，或升级套餐 |
| 403 | 权限不足 | 检查 JWT scopes 是否具备 `memory.read/write/clear/admin` |
| 404 | 资源不存在 | 检查 id 是否属于当前 tenant |
| 409 | 安全策略冲突 | 需要 `confirm=true`、避免重复 clear，或调整操作（如 `tenant_clear_in_progress`） |
| 413 | 请求体过大 | 减小 payload（对话建议按 turn 分批） |
| 422 | schema 校验失败 | 对齐字段类型/枚举值（常见于 graph upsert） |
| 429 | 限流 | 按 `Retry-After` 退避重试 |
| 503 | 熔断/临时不可用 | 按 `Retry-After` 退避重试 |
| 504 | 高成本端点超时 | 降低 topk/关闭扩展/缩小过滤范围后重试 |
| 5xx | 服务端错误 | 结合 `trace`/服务端日志排障 |

重试建议（务实版）：
- 仅对 `429/503/504` 做有限重试（指数退避 + 上限），其余当作“代码/数据问题”修正再试。

---

## 7. 限制与性能

### 7.1 请求体大小

- POST/PUT/PATCH 超过阈值直接 `413`。
- 对话写入强烈建议：**turn 粒度**而不是“整段拼接”。

### 7.2 写接口限流

- 限流只作用于变更接口（写/改/删/配置/graph upsert/admin）。
- 触发时返回 `429` + `Retry-After: 60`。

### 7.3 高成本端点：超时与熔断

高成本端点：
- `POST /search`
- `POST /timeline_summary`
- `POST /graph/v1/search`

行为：
- 单次超时：`504`
- 熔断打开：`503`（附带 `Retry-After`）

---

## 8. 兼容性与版本治理

### 8.1 版本路径

- Memory HTTP：当前为“未显式版本化”的稳定路径（如 `/search`、`/write`）。破坏性变更应新增新端点而不是改语义。
- Graph HTTP：
  - `/graph/v0/*`：稳定读写（出现破坏性变更时 **新增 v1**，v0 保持可用）
  - `/graph/v1/*`：承载新一代能力（例如更强的 event search）

### 8.2 兼容性底线

- 新增字段必须向后兼容（旧客户端忽略即可）。
- 破坏性变更必须通过新增路径/新增字段承载，并在文档中明确标注迁移方式。

---

## 9. 最佳实践：对话接入（Session Write）

> 重要：对外接入优先使用 **`POST /ingest/dialog/v1`**（SDK 的 `commit()` 就是调用该端点）。  
> `session_write` 不是独立 HTTP 端点；它是 Memory 模块提供的**高层编排 API（SDK/Client API）**，内部会调用 `/write` + `/graph/v0/upsert` +（可选）LLM 抽取。

#### 服务端异步处理管线
```mermaid
graph TD
    Client[Client / SDK] -->|POST| API[Ingest API<br/>/ingest/dialog/v1]
    
    API -->|1. Enqueue| Queue[(Job Queue<br/>Redis/Mem)]
    API -- Return Job ID --> Client
    
    Queue -->|2. Dequeue| Worker[Async Worker]
    
    subgraph Stage2 [清洗与切分]
        Worker --> Valid{校验}
        Valid --> Chunk[Turn 分块]
    end
    
    subgraph Stage3 [理解与存储]
        Chunk --> LLM[LLM 抽取器]
        LLM -->|Entities/Rels| Graph_Writer
        LLM -->|Semantics| Vec_Writer
        
        Graph_Writer --> TKG[(TKG Graph)]
        Vec_Writer --> Vec[(Vector DB)]
    end
    
    style Client fill:#e3f2fd
    style API fill:#fff3e0
    style Worker fill:#f3e5f5
    style TKG fill:#e8f5e9
    style Vec fill:#e8f5e9
```

补充：Stage3 的 LLM 抽取采用**统一抽取**（事件 + 知识同一次输出），按 session 边界 + max_turns 分段并发，减少阻塞与超时风险。


### 9.1 你应该在什么时候调用

上游产品在检测到“会话关闭/结束”时，固定调用一次，把本次会话的 turn 列表整体交给 Memory。

### 9.2 你需要提供什么（最小可用）

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `user_tokens` | `string[]` | 是 | 用户身份 token 列表 |
| `session_id` | `string` | 是 | 会话稳定 ID（用于幂等/去重） |
| `memory_domain` | `string` | 否 | 默认 `dialog` |
| `turns` | `object[]` | 是 | turn 列表（见下节） |
| `commit_id` | `string` | 强烈建议 | 幂等键（建议每次提交都带，便于重试与去重） |
| `cursor.base_turn_id` | `string \| null` | 否 | 增量提交游标（上次已提交的最后一个 turn_id） |

说明：
- `tenant_id` 不在 body 内传递；租户边界来自 `X-Tenant-ID` 或 `Authorization`（见 2. 鉴权与安全）。
- 完整 HTTP 请求格式请参考 `POST /ingest/dialog/v1`（见 5.18.1）。

### 9.3 Turn Schema（无损原话是硬约束）

> “无损”意思是：你可以过滤噪音，但**保留下来的文本必须保持原句不改写**，否则证据对齐与解释链会失真。

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `text` / `content` | `string` | 是 | 原话文本（二选一） |
| `role` / `speaker` | `string` | 强烈建议 | 推荐 `user/assistant/tool/system`；缺失会影响归因与实体抽取 |
| `timestamp_iso` | `string` | 强烈建议 | ISO8601（用于 L2 时序能力） |
| `dia_id` | `string` | 否 | 上游 turn 稳定定位符（用于证据对齐） |

关于“未命名实体”的处理（例如 `face1`）：
- 不要强行造名字；允许 `name=null`，用稳定 `id/cluster_label/manual_name` 后续再 merge/resolve。

### 9.4 强约束建议（别写成“无用之功”）

1. 不要把整段会话拼成一个大字符串只写 1 条 turn  
2. 必须按 turn 切分（至少按 role）  
3. 尽量提供 `timestamp_iso`（否则时序问题只能语义猜）  
