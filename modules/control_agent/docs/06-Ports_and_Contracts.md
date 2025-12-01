# 06. Ports & Contracts — 统一端口与数据模型

## 6.1 Ports（稳定契约）

- LLMPort: `chat(messages: List[Dict], tools: Optional[List[Dict]], response_format: Optional[Dict]) -> Dict`
- DevicePort: `execute(Action) -> DeviceResult`, `execute_many(List[Action]) -> List[DeviceResult]`, `get_status`, `list_devices`
- MemoryPort: `search(query, topk, filters, ...) -> SearchResult`, `write/update/delete/link`
- Memory Graph API（通过 MemoryPort 暴露）：`graph_upsert_v0(GraphUpsertRequest)`、`graph_list_events(...)`、`graph_list_places(...)`、`graph_event_detail(...)`、`graph_place_detail(...)`。所有调用需显式传入 `tenant_id`，遵循 Graph v0.1 schema。
- Graph Schema / 实战指南：详见 `modules/memory/docs/graph_v0_usage.md`（HTTP API 调用示例）与 `/docs/时空知识记忆系统构建理论/3. Schema 层/TKG-Graph-v0.1.md`（结构定义）。这两份文档描述了 MediaSegment/Evidence/Entity 等节点字段、端点路径及租户治理要求，是下文 `GraphUpsertRequest` 的权威来源。

## 6.2 DTO（核心模型）

### 6.1.1 LLMPort.chat 详细

- 入参：
  - `messages: List[Dict]`（系统/用户/助手消息）
  - `tools: List[Dict] | None`（可选，函数调用）
  - `response_format: Dict | None`（可选，JSON Schema 等强约束输出配置）
- 出参：`{"content": str, "usage": {...}, "parsed"?: any}`
- 说明：当提供 `response_format` 时，适配器应尽量在 `parsed` 字段返回已解析结构；否则由上层在 `content` 做容错解析。

- Action：动作标识/目标/参数/依赖/层级/超时/重试/幂等等
- ExecutionPlan：动作列表/版本/元数据/DAG 边
- RiskAssessment：风险级别/是否需要确认/因素
- ConfirmationRequest/Response：确认请求与响应
- ControlResult：`status in {success, failed, pending, awaiting_confirmation}` + 消息/计划/确认/错误/trace_id

```mermaid
classDiagram
  class Action {
    +string action_id
    +string name
    +string target
    +map params
    +list depends_on
    +int layer
  }
  class ExecutionPlan {
    +string plan_id
    +list~Action~ actions
    +map metadata
  }
  class RiskAssessment {
    +string level
    +bool requires_confirmation
    +list factors
  }
  class ControlResult {
    +string status
    +ExecutionPlan plan
    +string message
    +string trace_id
  }
  ExecutionPlan --> Action
  ControlResult --> ExecutionPlan
  ControlResult --> RiskAssessment
```

## 6.3 约束

- Domain 层保持纯净：不得在领域代码发起 I/O；副作用经 Ports 与服务编排。
- 仅通过模块公共入口暴露 API；跨包依赖收敛至 Ports/DTO。

## 6.4 字段参考表（DTO 明细）

Action

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| action_id | string | 动作唯一标识 |
| name | string | 动作名称，如 turn_on 等 |
| target | string | 目标，如 light.living_room |
| params | map | 参数键值对 |
| depends_on | list[string] | 依赖的前置动作 ID |
| layer | int | 拓扑层级，同层可并行 |
| timeout_ms | int | 超时时间 |
| retry_max_attempts | int | 最大重试次数 |
| idempotency_key | string | 幂等键 |
| description | string | 描述 |
| category | string | 类别，如 device, memory |

ExecutionPlan

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| plan_id | string | 计划 ID |
| version | string | 版本号 |
| actions | list[Action] | 动作列表 |
| metadata | map | 元数据，如 domain, planner |
| dag_edges | list[tuple] | 依赖边 from,to |

RiskFactor

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| code | string | 风险码 |
| message | string | 风险描述 |
| severity | string | low, medium, high |
| action_id | string | 关联动作 ID（可选） |

RiskAssessment

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| level | string | 风险等级 |
| requires_confirmation | bool | 是否需确认 |
| factors | list[RiskFactor] | 风险因子 |
| policy_notes | string | 策略说明 |

ConfirmationRequest

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| request_id | string | 确认请求 ID |
| summary | string | 摘要 |
| plan | ExecutionPlan | 关联计划 |
| factors | list[RiskFactor] | 触发原因 |
| created_at | datetime | 创建时间 |
| expires_at | datetime | 过期时间（可选） |

ControlResult

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| status | string | success failed pending awaiting_confirmation |
| message | string | 文本消息 |
| plan | ExecutionPlan | 计划（可选） |
| confirmation_request | ConfirmationRequest | 待确认对象（可选） |
| error | string | 错误详情（可选） |
| trace_id | string | 跟踪 ID |
| request_id | string | 请求 ID（可选） |

DeviceResult

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| action_id | string | 动作 ID |
| status | string | success or error |
| error_message | string | 错误文本（可选） |
| execution_time_ms | int | 执行耗时（可选） |
| raw | map | 原始适配器结果（可选） |

SearchFilters（MemoryPort）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| user_id | list[string] | 用户 ID 列表 |
| memory_domain | string | 记忆域 |
| run_id | string | 会话 ID |

SearchResult（MemoryPort）

| 字段 | 类型 | 说明 |
| --- | --- | --- |
| hits | list | 命中集合（实现相关） |
| neighbors | map | 近邻图数据 |
| hints | string | 给 LLM 的提示文本 |
| trace | map | 调试跟踪数据 |

## 6.5 Tool Schemas（函数参数 JSON Schema 初稿）

为保证 Function Calling/Tool 调用的稳定性，使用固定 JSON Schema（Draft 2020-12）描述参数。以下为两类典型工具示例：

### 6.5.1 device.execute

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "device_execute",
  "type": "object",
  "properties": {
    "action_id": {"type": "string"},
    "name": {"type": "string"},
    "target": {"type": "string"},
    "params": {"type": "object", "additionalProperties": true},
    "timeout_ms": {"type": "integer", "minimum": 1000}
  },
  "required": ["action_id", "name", "target"],
  "additionalProperties": false
}
```

语义：执行单个设备动作（如 move_joint、toggle、set_speed），`params` 为设备/网关自定义键值。

### 6.5.2 memory.search

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "memory_search",
  "type": "object",
  "properties": {
    "query": {"type": "string"},
    "topk": {"type": "integer", "minimum": 1, "maximum": 50},
    "filters": {
      "type": "object",
      "properties": {
        "user_id": {"type": "array", "items": {"type": "string"}},
        "memory_domain": {"type": "string"},
        "run_id": {"type": "string"}
      },
      "required": ["user_id"],
      "additionalProperties": false
    },
    "expand_graph": {"type": "boolean"},
    "threshold": {"type": "number", "minimum": 0, "maximum": 1}
  },
  "required": ["query"],
  "additionalProperties": false
}
```

语义：检索与当前请求相关的上下文，供 Tail 注入“单卡片”。

> 备注：以上 Schema 仅为初稿，实际工程中可在 `docs/contracts/tools/` 下按版本管理（schema_v），并为不同 Gateway（机械臂、视觉系统、外部 API）扩展具体工具族。
