# ADK 开发者说明文档（Layer 1）

版本：`v2.4`
更新日期：`2026-02-27`
适用范围：`MOYAN_AGENT_INFRA/modules/memory/adk`（Layer 1 ADK Tools）

---

## 1. 文档目的与适用范围

本文档面向三类读者：

- **Agent / ADK 开发者**：要把 Memory 能力接入 Agent，从 §3 开始读
- **Memory Infra 维护者**：要了解 ADK 对底层 API 的封装语义，从 §7 开始读
- **产品/架构决策者**：要理解 Layer 0 / 1 / 2 边界，读 §2

本文档是**实现事实手册**，描述当前已落地的代码行为。规划与完整规范蓝图请参考：

- `docs/时空知识记忆系统构建理论/8. Python SDK 、api 、mcp设计/语义记忆与状态API_Agent可用性评估及ADK改造遵循_v1.md`

与 Layer 0 的关系：

- Layer 0 HTTP API 契约见 `开发者API 说明文档.md`（鉴权、写入、检索、图谱等完整 HTTP 接口）
- 本文档只覆盖 **Layer 1 ADK 工具函数**（Python 语义包装层），不重复 Layer 0 内容

---

## 2. 30 秒理解 ADK

### 2.1 三层架构

```
Layer 0: Infra API
  形态：/memory/v1/*、/memory/state/* HTTP 端点
  职责：原子、确定性、可测的图查询 / 状态查询

Layer 1: ADK Tools（← 本文档）
  形态：Python async 工具函数
  职责：resolve → normalize → call → wrap
  输出：统一 ToolResult（LLM 可见层 + 调试层分离）

Layer 2: Semantic Router API（已实现：单工具 v1）
  形态：GET /memory/agentic/tools、POST /memory/agentic/execute、POST /memory/agentic/query
  职责：自然语言 → 单工具路由 → 结构化返回（不生成自然语言答案）
  选模：`memory.llm.agentic_router`（回退 `memory.llm.text`，可 env 覆盖）
  可观测：query 响应包含 `meta.provider` + `meta.model`
```

### 2.2 Layer 1 明确不做的事

- 不做自然语言答案生成
- 不做多步工具编排（如 `quotes → explain` 自动串联）
- 不直接实现 retrieval / graph search（依赖 Infra 的内置选路与 fallback）
- 不直接暴露 Layer 0 `/retrieval/dialog/v2` 的实验调参项（如 `dialog_v2_reranker`、`dialog_v2_test_ablation`、各 route toggle）
- 不修改 Infra API 契约（只做包装和映射）
- 不处理 HTTP 鉴权（鉴权是 InfraAdapter 的责任）

### 2.3 ADK 解决了什么问题

底层 18 个 API 有 7 种不同的方式表达"没找到"（`found=false`、`404`、`200+null`、`timeline=[]`、`last_mentioned=null`、`quotes=[]`、`503 纯文本`）。ADK 把它们统一为：

```json
{"matched": false}
```

一个字段。`bool`。Agent 只需学一套判断规则。

---

## 3. 快速接入（开箱即用）

> 首屏结论：优先用 `create_memory_runtime(...)`，不要手写运行时。

### 3.1 三行接入

```python
from modules.memory.adk import create_memory_runtime

runtime = create_memory_runtime(base_url="http://127.0.0.1:8000", tenant_id="t1", user_tokens=["u:alice"])
```

```python
async with runtime:
    result = await runtime.entity_profile(entity="张三")
    print(result.to_llm_dict())
```

### 3.2 给 Agent 定义工具列表

```python
# 默认仅返回 default_enabled 工具（5 个核心查询工具）
openai_tools = runtime.get_openai_tools()
mcp_tools = runtime.get_mcp_tools()

# 按需注入：只打开 explain + 状态工具
extra_tools = runtime.get_openai_tools(names=["explain", "entity_status", "status_changes", "state_time_since"])
```

### 3.3 结果读取（统一 4 字段）

```python
tool_res = await runtime.time_since(entity="张三", topic="项目推进")
llm_payload = tool_res.to_llm_dict()    # matched / needs_disambiguation / message / data
debug_payload = tool_res.to_debug_dict()  # 仅日志，不送入 LLM 上下文
```

### 3.4 高级用法：自定义 adapter（保留）

当你需要自定义鉴权、网关、重试策略时，再改成手工组装：

```python
from modules.memory.adk import HttpMemoryInfraAdapter, MemoryAdkRuntime

infra = HttpMemoryInfraAdapter(
    base_url="https://memory-api.internal",
    tenant_id="t1",
    auth_token="xxx",
    timeout_s=20.0,
)
runtime = MemoryAdkRuntime(
    tenant_id="t1",
    infra=infra,
    user_tokens=["u:alice"],
)
```

状态类工具支持注入 `when_parser` / `time_range_parser`（用于自然语言时间解析）；未注入时只接受 ISO 时间。

---

## 4. 租户隔离与安全语义

> ADK 层（Layer 1）不处理鉴权，但开发者必须理解隔离边界，否则会出数据安全事故。

### 4.1 隔离层级

```
Tenant（硬隔离）→ User（user_tokens 隔离）→ Domain（memory_domain 分区）
```

- **Tenant**：数据隔离主边界。`tenant_id` 决定查询作用域；最终隔离强度取决于服务端鉴权与 token-tenant 绑定策略。
- **User**：同租户内用户维度隔离。`user_tokens` 决定查询用户范围；若缺省可能退化为更宽范围（由运行时默认值决定）。
- **Domain**：业务域分区（如 `dialog / profile / coding`），由 `memory_domain` 控制。

### 4.2 关键安全约定

**Runtime 必须 tenant-scoped**

```python
# ✅ 正确：一个 Runtime 绑定一个租户
runtime_a = create_memory_runtime(base_url="http://127.0.0.1:8000", tenant_id="tenant_a")
runtime_b = create_memory_runtime(base_url="http://127.0.0.1:8000", tenant_id="tenant_b")

# ❌ 错误：运行时切换 tenant_id
runtime.tenant_id = "tenant_b"  # 不要这么做
```

**user_tokens 应显式传入**

```python
# ✅ 推荐：Agent 场景始终显式传入
runtime = create_memory_runtime(
    base_url="http://127.0.0.1:8000",
    tenant_id="t1",
    user_tokens=["u:alice"],  # 只查 alice 的数据
)

# ⚠️ 未显式传入时 runtime 会派生默认 user_tokens（当前实现为 u:{tenant_id}）
# 在多用户会话场景应在每次调用时覆盖 user_tokens，避免串用上下文。
runtime = create_memory_runtime(base_url="http://127.0.0.1:8000", tenant_id="t1")
```

**InfraAdapter 的安全责任**

ADK 工具函数不处理 HTTP 鉴权。鉴权头（`Authorization` / `X-Tenant-ID`）的注入是 `InfraAdapter` 内部实现的责任。详见 `开发者API 说明文档.md` §2。

---

## 5. 统一返回结构与错误语义

### 5.1 `ToolResult`（LLM 可见层）

所有 ADK 工具统一返回 `ToolResult`，对 LLM / Agent 暴露固定 4 字段：

| 字段 | 类型 | 语义 |
| --- | --- | --- |
| `matched` | `bool` | 是否有业务结果（统一底层 `found/404/空数组/空时间线/null` 的 7 种差异） |
| `needs_disambiguation` | `bool` | 是否需要歧义消解（实体歧义、属性歧义） |
| `message` | `str \| null` | 给 Agent 的一句话说明（错误原因、AND 语义提醒、数据质量提醒等） |
| `data` | `object \| null` | 业务结果（结构随工具而变化） |

实现：`modules/memory/adk/models.py` → `ToolResult`

工厂方法：

- `ToolResult.success(data=..., debug=...)` — 命中时使用
- `ToolResult.no_match(message=...)` — 未命中时使用
- `ToolResult.disambiguation(data=..., debug=...)` — 歧义时使用

### 5.2 `ToolDebugTrace`（调试层）

调试层不进入 LLM 上下文，用于日志、排障、观测：

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| `tool_name` | `str` | 工具名 |
| `source_mode` | `str \| null` | `graph_filter / retrieval_rag / null`（best effort，见 §9.1） |
| `error_type` | `str \| null` | 统一错误类型（见下表） |
| `retryable` | `bool` | 是否建议框架层重试 |
| `resolution_meta` | `dict \| null` | 实体解析/属性映射/时间归一等过程信息 |
| `raw_api_response_keys` | `list[str] \| null` | 底层返回字段索引（排障用） |
| `fallback_used` | `bool` | 是否触发 fallback（如 retrieval） |
| `extras` | `dict` | 工具特有调试信息（`api_route`、`heavy_expand`、`filter_semantics` 等） |

实现：`modules/memory/adk/models.py` → `ToolDebugTrace`

### 5.3 统一错误归一化

ADK 将底层 HTTP / 异常归一化为统一错误语义：

| `error_type` | 典型来源 | `retryable` | Agent 应如何处理 |
| --- | --- | --- | --- |
| `invalid_input` | 400 / ADK 前置校验 | `false` | 检查参数后重新调用 |
| `not_found` | 404 | `false` | 正常无结果 |
| `rate_limit` | 429 / `503 temporarily unavailable` | `true` | 等待后重试 |
| `timeout` | 504 / `TimeoutError` | `true` | 等待后重试 |
| `server_error` | 5xx（非 503/504 特例） | `true` | 等待后重试 |
| `transport_error` | 网络连接异常 | `true` | 检查网络后重试 |
| `internal_error` | 非预期异常 / 类型错误 | `false` | 上报开发者 |

实现：`modules/memory/adk/errors.py` → `AdkErrorInfo`、`normalize_exception`、`normalize_http_error`

---

## 6. Agent 工具列表与动态注入

> 工具定义的单一信源是 `modules/memory/adk/tool_definitions.py`。  
> 文档中的工具清单、schema 示例均以该文件为准。

### 6.1 推荐工具分组

#### A. 默认加载（通用对话 Agent，建议 5 个）

```
entity_profile    查询实体画像（事实、关系、近期事件）
topic_timeline    查询话题时间线（事件列表 + 可选原话/实体展开）
time_since        查询最后一次提及的时间距离
quotes            查询原话/引述
relations         查询实体间的共现关系
```

> 覆盖大多数"人物/话题/原话/关系/最近提及"问题，5 个工具降低 LLM tool selection 压力。

### 6.1.1 用户意图 -> 工具速查表

| 用户意图（示例） | 推荐工具 | 备注 |
| --- | --- | --- |
| “张三最近在忙什么？” | `entity_profile` | 默认 `include=[facts,relations,events]` |
| “项目推进有哪些进展？” | `topic_timeline` | 默认轻量时间线 |
| “上次聊项目推进是什么时候？” | `time_since` | `entity+topic` 为 AND 语义 |
| “张三原话怎么说？” | `quotes` | 默认 `limit=5` |
| “张三和李四什么关系？” | `relations` | 当前仅 `co_occurs_with` |
| “这条结论的依据是什么？” | `explain` | 需先拿到 `event_id` |
| “我有哪些实体可以查？” | `list_entities` | 低频发现/浏览 |
| “我有哪些话题可以查？” | `list_topics` | 低频发现/浏览 |
| “张三现在的工作状态？” | `entity_status` | 状态类，按需注入 |
| “张三最近状态怎么变的？” | `status_changes` | 状态类，按需注入 |
| “这个状态多久没变？” | `state_time_since` | 状态类，按需注入 |

#### B. 按需注入（上下文触发）

```
explain           查询事件的证据链（需要 event_id）
entity_status     查询实体的状态属性值（当前/历史某时刻）
status_changes    查询状态变化历史
state_time_since  查询距离上次状态变化的时间
```

触发建议：

- 用户追问"依据/证据/为什么这么说" → 注入 `explain`
- 用户问"状态/现在/当时/变化/多久没变" → 注入状态类工具

#### C. 低频发现工具（已实现）

```
list_entities     枚举实体列表（支持游标和可选自动翻页）
list_topics       枚举话题列表（支持游标和可选自动翻页）
```

#### D. 未实现（规划中）

```
find_entity       独立的实体探索工具（当前仅有内部 _resolve_if_needed）
review_pending    ops 审核工具
```

### 6.2 动态工具注入示例

```python
DEFAULT_TOOL_NAMES = ["entity_profile", "topic_timeline", "time_since", "quotes", "relations"]
STATUS_TOOL_NAMES = ["entity_status", "status_changes", "state_time_since"]
EXPLAIN_TOOL_NAMES = ["explain"]
DISCOVERY_TOOL_NAMES = ["list_entities", "list_topics"]

def select_tools_for_turn(user_query: str, *, has_event_id_in_context: bool) -> list[str]:
    q = user_query.lower()
    out = list(DEFAULT_TOOL_NAMES)
    if any(k in q for k in ["状态", "变化", "现在", "当时", "多久没变"]):
        out.extend(STATUS_TOOL_NAMES)
    if any(k in q for k in ["有哪些实体", "实体列表", "有哪些话题", "话题列表", "浏览"]):
        out.extend(DISCOVERY_TOOL_NAMES)
    if has_event_id_in_context or any(k in q for k in ["依据", "证据", "为什么这么说", "explain"]):
        out.extend(EXPLAIN_TOOL_NAMES)
    return list(dict.fromkeys(out))  # 去重，保序
```

### 6.3 Tool Registry 结构建议

```python
defs = runtime.get_tool_definitions(enabled_only=True)
executors = {
    "entity_profile": runtime.entity_profile,
    "topic_timeline": runtime.topic_timeline,
    "time_since": runtime.time_since,
    "quotes": runtime.quotes,
    "relations": runtime.relations,
}
tool_registry = {
    d.name: {
        "name": d.name,
        "description": d.description,
        "input_schema": d.input_schema,  # 单一信源：tool_definitions.py
        "executor": executors[d.name],
        "enabled": d.default_enabled,
    }
    for d in defs
}
```

---

## 7. 工具速查（当前实现状态）

### 7.1 已实现

| 工具名 | 对应 Infra API | 类别 |
| --- | --- | --- |
| `entity_profile` | `/memory/v1/entity-profile` | 记忆 |
| `time_since` | `/memory/v1/time-since` | 记忆 |
| `relations` | `/memory/v1/relations` | 记忆 |
| `quotes` | `/memory/v1/quotes` | 记忆 |
| `topic_timeline` | `/memory/v1/topic-timeline` | 记忆 |
| `explain` | `/memory/v1/explain` | 记忆 |
| `list_entities` | `/memory/v1/entities` | 发现 |
| `list_topics` | `/memory/v1/topics` | 发现 |
| `entity_status` | `/memory/state/current` + `/memory/state/at_time` | 状态 |
| `status_changes` | `/memory/state/what-changed` | 状态 |
| `state_time_since` | `/memory/state/time-since` | 状态 |

### 7.2 未实现（已在规范中定义）

| 工具名 | 对应 Infra API | 说明 |
| --- | --- | --- |
| `find_entity` | `/memory/v1/resolve-entity` | 可选探索工具，当前仅有内部 `_resolve_if_needed` |
| `review_pending` | `/memory/state/pending/*` | Wave 3 ops |

### 7.3 Layer 2 状态

| 能力 | 状态 |
| --- | --- |
| `GET /memory/agentic/tools` | ✅ 已实现（OpenAI/MCP tool schema 导出） |
| `POST /memory/agentic/execute` | ✅ 已实现（直接执行单工具） |
| `POST /memory/agentic/query`（单工具路由） | ✅ 已实现（不生成自然语言答案） |
| 路由模型配置（多 provider） | ✅ 已实现（`memory.llm.agentic_router` + `MEMORY_AGENTIC_ROUTER_*` 覆盖） |

---

## 8. 工具详细参考

> 每个工具的格式：**一句话设计意图** → 签名要点 → 关键行为 → JSON Schema。
>
> 注意：若代码与本文冲突，以 `modules/memory/adk/tool_definitions.py` 的定义为准。

### 8.1 记忆类工具

#### `entity_profile` —— "一个实体的全面画像"

将 `/memory/v1/entity-profile` 包装为统一查询入口，返回实体的事实、关系、近期事件、可选原话和状态。

关键行为：

- 复用 `_resolve_if_needed` 解析实体
- `include` 列表白名单过滤（`facts`、`relations`、`events`、`quotes`、`states`），默认 `facts + relations + events`
- `limit` 为统一的结果数量上限，clamp `1..50`
- `503 temporarily unavailable` → `rate_limit + retryable`

实现：`memory_tools.py` → `entity_profile()`

```json
{
  "type": "object",
  "properties": {
    "entity": {"type": "string", "description": "实体名称，如 张三"},
    "entity_id": {"type": "string", "description": "已知实体 ID 时直传，跳过解析"},
    "include": {
      "type": "array",
      "items": {"type": "string", "enum": ["facts", "relations", "events", "quotes", "states"]},
      "description": "需要包含的数据类型，默认 facts + relations + events"
    },
    "limit": {"type": "integer", "minimum": 1, "maximum": 50, "description": "结果数量上限"}
  },
  "additionalProperties": false
}
```

#### `time_since` —— "最后一次提及是什么时候"

将 `/memory/v1/time-since` 包装，支持 entity + topic 的 AND/OR 语义查询。

关键行为：

- 支持 `entity/topic` 语义参数 + `entity_id/topic_id/topic_path` 高级直通
- **entity + topic 同时传入时自动补 AND 语义提示**（LLM 可见层 `message` 明确说明"查的是该实体在该话题下的最近一次"）
- `last_mentioned=null` → `matched=false`
- 调试层记录 `filter_semantics`（`AND / entity_only / topic_only`）

实现：`memory_tools.py` → `time_since()`

```json
{
  "type": "object",
  "properties": {
    "entity": {"type": "string"},
    "topic": {"type": "string"},
    "entity_id": {"type": "string"},
    "topic_id": {"type": "string"},
    "topic_path": {"type": "string"},
    "time_range": {
      "type": "object",
      "properties": {
        "start": {"type": "string"}, "end": {"type": "string"},
        "start_iso": {"type": "string"}, "end_iso": {"type": "string"}
      },
      "additionalProperties": false
    },
    "memory_domain": {"type": "string"},
    "limit": {"type": "integer", "minimum": 1, "maximum": 50}
  },
  "additionalProperties": false
}
```

#### `relations` —— "found ≠ matched"

将 `/memory/v1/relations` 包装，底层 `found=true`（实体解析成功）但 `relations=[]` 时，ADK 返回 `matched=false`（"找到实体但没有关系"）。

关键行为：

- `relation_type` 前置收敛（当前仅支持 `co_occurs_with`）
- 复用 `_resolve_if_needed`
- 三层语义拆分：实体未找到 → "未找到实体"；实体找到但无关系 → "未找到关系"；有关系 → 正常返回

实现：`memory_tools.py` → `relations()`

```json
{
  "type": "object",
  "properties": {
    "entity": {"type": "string"},
    "entity_id": {"type": "string"},
    "relation_type": {"type": "string", "enum": ["co_occurs_with"], "default": "co_occurs_with"},
    "time_range": {"type": "object"},
    "limit": {"type": "integer", "minimum": 1, "maximum": 50}
  },
  "additionalProperties": false
}
```

#### `quotes` —— "实体歧义严格终止"

将 `/memory/v1/quotes` 包装。ADK 不沿用底层"候选 + 继续查询"的混合行为——**歧义时立即终止，要求用户消歧**。

关键行为：

- 三条查询路径：entity-only / topic-only / entity+topic
- 实体歧义时 `needs_disambiguation=true`，不继续查询
- `limit` clamp `1..10`（默认 `5`）
- 调试层标记 `source_mode`（若底层返回 trace）和 `fallback_used`

实现：`memory_tools.py` → `quotes()`

```json
{
  "type": "object",
  "properties": {
    "entity": {"type": "string"},
    "topic": {"type": "string"},
    "entity_id": {"type": "string"},
    "topic_id": {"type": "string"},
    "topic_path": {"type": "string"},
    "time_range": {"type": "object"},
    "memory_domain": {"type": "string"},
    "limit": {"type": "integer", "minimum": 1, "maximum": 10}
  },
  "additionalProperties": false
}
```

#### `topic_timeline` —— "轻量优先，展开可选"

将 `/memory/v1/topic-timeline` 包装。默认返回轻量时间线（不带原话/实体），通过 `include` 参数按需展开。

关键行为：

- `include` 列表 → `with_quotes / with_entities`（仅允许 `quotes` 和 `entities`）
- 默认轻量（不展开），`include=["quotes"]` 触发展开
- `limit` clamp `1..20`
- `timeline=[]` → `matched=false`
- 调试层记录 `heavy_expand=true/false`（是否请求了展开）
- `keywords` 会自动去重（casefold 级别）

实现：`memory_tools.py` → `topic_timeline()`

```json
{
  "type": "object",
  "properties": {
    "topic": {"type": "string"},
    "topic_id": {"type": "string"},
    "topic_path": {"type": "string"},
    "keywords": {"type": "array", "items": {"type": "string"}},
    "time_range": {"type": "object"},
    "include": {
      "type": "array",
      "items": {"type": "string", "enum": ["quotes", "entities"]},
      "description": "需要展开的子数据，默认不展开"
    },
    "limit": {"type": "integer", "minimum": 1, "maximum": 20},
    "session_id": {"type": "string"},
    "memory_domain": {"type": "string"}
  },
  "additionalProperties": false
}
```

#### `explain` —— "原子工具，不做搜索"

将 `/memory/v1/explain` 包装。只接受 `event_id`，返回该事件的结构化证据链。**不内置事件搜索，不接受模糊事件引用**。

关键行为：

- 空白 `event_id` 前置拦截（`invalid_input`）
- 缺省 `user_tokens` 自动派生 `u:{tenant_id}`
- 返回 `event / entities / places / timeslices / evidences / utterances / knowledge` 完整 bundle
- `found=false` 时返回 `matched=false`，但保留 bundle 结构（便于排查）

实现：`memory_tools.py` → `explain()`

```json
{
  "type": "object",
  "properties": {
    "event_id": {"type": "string", "description": "事件 ID（必填）"},
    "memory_domain": {"type": "string"}
  },
  "required": ["event_id"],
  "additionalProperties": false
}
```

#### `list_entities` —— "实体发现/浏览工具"

将 `/memory/v1/entities` 包装为低频发现工具，支持游标续页与可选自动翻页聚合。

关键行为：

- `mentioned_since` 前置校验（非 ISO 直接 `invalid_input`）
- `limit` clamp `1..50`
- 支持 `cursor`（opaque token）；非法 cursor 会回退首页并在 `message/debug` 标注
- 可选 `auto_page=true`（最多 `max_pages<=3`）聚合多页
- 空结果返回 `matched=false`

实现：`memory_tools.py` → `list_entities()`

#### `list_topics` —— "话题发现/浏览工具"

将 `/memory/v1/topics` 包装为低频发现工具，支持按路径/事件数过滤与分页。

关键行为：

- `min_events` 归一化到 `>=0`
- `limit` clamp `1..50`
- 支持 `cursor` 与可选 `auto_page`
- `status_thresholds` 进入调试层（不进入 LLM 可见层）
- 空结果返回 `matched=false`

实现：`memory_tools.py` → `list_topics()`

### 8.2 状态类工具

> 状态类工具共享 `prepare_state_query_preflight` 前置链路（实体解析 + 属性映射），在任何一步失败时前置终止。

#### `entity_status` —— "一个工具吃两个 API"

统一封装 `/memory/state/current`（无 `when`）和 `/memory/state/at_time`（有 `when`）。Agent 不需要区分哪个 API。

关键行为：

- `when=null` → 走 `/memory/state/current`
- `when="2026-02-25T00:00:00+08:00"` → 走 `/memory/state/at_time`
- 复用 `prepare_state_query_preflight`（实体解析 + 属性映射）
- `when` 解析失败前置拦截（`invalid_input`）
- 属性映射歧义 → `needs_disambiguation=true`（返回 `property_candidates`）
- 可注入 `when_parser` 支持自然语言时间（见 §3.4）

实现：`state_tools.py` → `entity_status()`

```json
{
  "type": "object",
  "properties": {
    "entity": {"type": "string", "description": "实体名称"},
    "entity_id": {"type": "string", "description": "已知实体 ID"},
    "property": {"type": "string", "description": "状态属性名（如 工作状态、心情）"},
    "property_canonical": {"type": "string", "description": "已知规范属性名时直传"},
    "when": {"type": "string", "description": "查询时间点（ISO 格式或自然语言，需注入 when_parser）"}
  },
  "additionalProperties": false
}
```

#### `status_changes` —— "状态变化历史"

封装 `/memory/state/what-changed`，返回时间范围内的状态变化记录。

关键行为：

- `time_range/when` 前置归一与校验
- `order` 非法值归一为 `desc`（调试层标记 `order_normalized=true`）
- `limit` clamp `1..50`（默认 `20`）
- `items=[]` → `matched=false`（非错误）
- 可注入 `time_range_parser` 支持自然语言时间范围（见 §3.4）

实现：`state_tools.py` → `status_changes()`

```json
{
  "type": "object",
  "properties": {
    "entity": {"type": "string"},
    "entity_id": {"type": "string"},
    "property": {"type": "string"},
    "property_canonical": {"type": "string"},
    "when": {"type": "string", "description": "自然语言时间范围（需注入 time_range_parser）"},
    "time_range": {
      "type": "object",
      "properties": {
        "start": {"type": "string"}, "end": {"type": "string"},
        "start_iso": {"type": "string"}, "end_iso": {"type": "string"}
      },
      "additionalProperties": false
    },
    "order": {"type": "string", "enum": ["asc", "desc"], "default": "desc"},
    "limit": {"type": "integer", "minimum": 1, "maximum": 50}
  },
  "additionalProperties": false
}
```

#### `state_time_since` —— "距离上次变化多久了"

封装 `/memory/state/time-since`，返回距离上次状态变化的时间。

关键行为：

- `404 state_not_found` → `matched=false`
- `last_changed_at` 缺失时仍返回 `matched=true`，并给出"时间信息不完整，结果仅供参考"提示
- 保留 `seconds_ago`、`value`（上次变化时的值）
- 可注入 `time_range_parser`（见 §3.4）

实现：`state_tools.py` → `state_time_since()`

```json
{
  "type": "object",
  "properties": {
    "entity": {"type": "string"},
    "entity_id": {"type": "string"},
    "property": {"type": "string"},
    "property_canonical": {"type": "string"},
    "when": {"type": "string"},
    "time_range": {
      "type": "object",
      "properties": {
        "start": {"type": "string"}, "end": {"type": "string"},
        "start_iso": {"type": "string"}, "end_iso": {"type": "string"}
      },
      "additionalProperties": false
    }
  },
  "additionalProperties": false
}
```

---

## 9. 调试与观测

### 9.1 `source_mode` 取值说明

| 值 | 含义 |
| --- | --- |
| `graph_filter` | 底层走图结构化过滤 |
| `retrieval_rag` | 底层走 retrieval/RAG fallback |
| `null` | 未拿到 trace 或无法推断 |

**重要**：ADK 默认传 `debug=False` 给底层 API，因此 `source_mode` 是 **best effort 推断**：

- 有 trace 时：从 `resp.trace.source` 映射
- 无 trace 时：entity-only 查询通常推断为 `graph_filter`，其他返回 `null`

这不影响业务结果，但在排障时需要注意 `null` 不代表"未走 graph"。

### 9.2 `fallback_used`

标记是否发生 retrieval fallback，当前在以下工具落地：

- `quotes`：topic 查询可能触发 retrieval fallback
- `topic_timeline`：同上

### 9.3 `resolution_meta` 典型内容

```json
{
  "entity": {"input": "张三", "resolved_id": "ent_001", "match_type": "exact"},
  "topic": {"input": "项目推进", "topic_id": null, "topic_path": null},
  "query": {"limit_input": 100, "limit": 50, "filter_semantics": "AND"},
  "time_range": {"normalized": {"start_iso": "...", "end_iso": "..."}}
}
```

---

## 10. 共享基础件参考

> 以下组件是工具函数的内部依赖，不作为 Agent 工具暴露。

### 10.1 `_resolve_if_needed`

实体解析共享组件，统一处理所有涉及实体参数的工具的前置步骤。

策略：**歧义即终止**

- `entity_id` 已知 → 直通，不调解析 API
- 缺少实体参数 → 立即返回 `matched=false`
- 调用 `/memory/v1/resolve-entity` → 唯一命中则取 ID，多候选则 `needs_disambiguation=true`
- 未命中 → `matched=false`

实现：`resolve.py` → `_resolve_if_needed()`

### 10.2 `StatePropertyVocabManager`

状态属性词表管理器，为状态类工具提供属性名的规范化映射。

能力：

- 从 `/memory/v1/state/properties` 拉取属性定义列表
- 进程内缓存（按 `tenant_id` 维度），支持 `force_refresh`
- `vocab_version` 变化感知（版本变化时自动刷新）
- 三级匹配优先级：`canonical → alias → normalized`
- 多候选时返回 `needs_disambiguation=true`

实现：`state_property_vocab.py` → `StatePropertyVocabManager`、`map_state_property()`

### 10.3 `prepare_state_query_preflight`

状态类工具的组合前置链路，串联以下步骤（任一步失败即终止）：

1. 检查 entity/entity_id 是否为空
2. `_resolve_if_needed` 解析实体
3. 加载属性词表
4. `map_state_property` 映射属性名
5. 返回 `(entity_id, property_canonical, resolution_meta)` 或终止结果

实现：`state_preflight.py` → `prepare_state_query_preflight()`

---

## 11. 测试与质量

### 11.1 ADK 单测覆盖

| 模块 | 测试文件 |
| --- | --- |
| 模型与错误归一化 | `test_adk_models.py`、`test_adk_errors.py` |
| Runtime / Adapter / ToolDefs | `test_adk_runtime.py`、`test_adk_infra_adapter.py`、`test_adk_tool_definitions.py` |
| 共享基础件 | `test_adk_resolve.py`、`test_adk_state_property_vocab.py`、`test_adk_state_preflight.py` |
| 状态类工具 | `test_adk_state_tools_entity_status.py`、`test_adk_state_tools_status_changes.py`、`test_adk_state_tools_state_time_since.py` |
| 记忆类工具 | `test_adk_memory_tools_entity_profile.py`、`test_adk_memory_tools_time_since.py`、`test_adk_memory_tools_relations.py`、`test_adk_memory_tools_quotes.py`、`test_adk_memory_tools_topic_timeline.py`、`test_adk_memory_tools_explain.py`、`test_adk_memory_tools_list_entities.py`、`test_adk_memory_tools_list_topics.py` |

共 19 个 `test_adk_*.py` 文件（含 Stage D），当前 `pytest modules/memory/tests/unit/test_adk_*.py -q` 为 `100 passed`。

### 11.2 回归命令

```bash
# 在 MOYAN_AGENT_INFRA 根目录，激活 .venv 后执行
pytest modules/memory/tests -q
```

截至本文更新：`609 passed, 6 skipped`

### 11.3 端到端测试（待建设）

当前 ADK 单测使用 mock，不碰真实服务。端到端测试方案规划中，详见 `modules/memory/adk/TODO.md`。

---

## 12. 后续计划

### 12.1 Layer 1 下一步

- Wave 3：`review_pending`（ops 审核工具，可后置）

### 12.2 Layer 2（已落地）

- `GET /memory/agentic/tools`：导出 OpenAI/MCP 工具定义
- `POST /memory/agentic/execute`：直接执行指定工具
- `POST /memory/agentic/query`：一次 LLM 调用完成意图识别 + 参数提取 + 单工具执行
- 返回统一结构化结果（不生成自然语言答案）
- 路由模型配置：优先读取 `memory.llm.agentic_router`（`modules/memory/config/memory.config.yaml`），缺省回退到 `memory.llm.text`
- 环境覆盖：`MEMORY_AGENTIC_ROUTER_PROVIDER` / `MEMORY_AGENTIC_ROUTER_MODEL` / `MEMORY_AGENTIC_ROUTER_BASE_URL`

### 12.3 Layer 2 对接约定（写在这里，避免后续踩坑）

**Router 调用 Layer 1 的输入输出边界**：

- Router 输入：自然语言 query
- Router 输出（结构化）：`query` + `tool_used` + `tool_params` + `tool_result`（`ToolResult.to_llm_dict()`）
- 可选 `debug`（不返回给终端用户）

**Router 不应做的事**：

- 不在 Router 内自己调用 Infra API（必须走 Layer 1）
- 不在 Router 内吞掉 `needs_disambiguation`
- 不把 `ToolDebugTrace` 整包塞给 LLM
- 不把 `explain` 变成"先搜索再解释"的复合工具

### 12.4 与 Layer 0 新增检索实验参数的关系

- 当前 Layer 0 `/retrieval/dialog/v2` 已支持一批面向 benchmark / 实验的高级参数：
  - `candidate_k`、`seed_topn`、`e_vec_oversample`、`graph_cap`、`rrf_k`
  - `enable_event_route`、`enable_evidence_route`、`enable_knowledge_route`、`enable_entity_route`、`enable_time_route`
  - `dialog_v2_reranker`
  - `dialog_v2_test_ablation`
- **ADK 默认不透出这些参数**。`create_memory_runtime(...)` 和 Layer 1 工具仍以稳定语义查询为主，不把 benchmark / 消融参数暴露给普通 Agent。
- 如果确实需要做检索实验、排序调参或消融分析，应直接调用 Layer 0 HTTP API，并以 `开发者API 说明文档.md` 中 `/retrieval/dialog/v2` 的参数说明为准。

---

## 13. 维护要求

后续每个 ADK 周期继续遵循：

1. **代码实现**
2. **测试验证**：新增/更新单测 + `modules/memory` 全量回归
3. **文档记录**：`modules/memory/adk/PROCESS.md` + `modules/memory/PROCESS.md`
4. **若发生对外接口变更**：同步更新本文档（`ADK开发者说明文档.md`）
