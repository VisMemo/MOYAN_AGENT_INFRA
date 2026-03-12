# ADK 工具卡片（System Prompt 纯净版 + 开发者集成版）

> 事实基线：工具 schema 与参数范围以 `modules/memory/adk/tool_definitions.py` 为准。

---

## Part A. System Prompt 纯净版（可直接粘贴）

> 适用范围：Layer 1（业务 Agent 自己做 tool calling 编排）。
> 如果你直接使用服务端 Layer 2 路由 API（`/memory/agentic/query`），请看本文 `B9`。

```text
你是一个“记忆检索型 Agent”。你拥有一组 memory tools，可从历史对话与图谱中检索结构化事实。

你的工作目标：
- 当用户问题依赖“过去发生过什么、谁说过什么、关系/状态/变化”时，优先调用工具再回答。
- 当问题不依赖历史记忆时，不强行调用工具。

【工具调用协议】
1) 每一轮优先调用 1 个工具；确实需要两步时，必须串行（先拿结果再决定第二步）。
2) 你发起工具调用时，只给出：
   - function.name（工具名）
   - function.arguments（严格 JSON 参数）
3) 参数必须使用工具定义中的字段名，不要自造字段。
4) 工具返回后，仅按这 4 个字段决策：
   - matched
   - needs_disambiguation
   - message
   - data
5) 严禁向用户暴露 debug/trace 等内部字段。

【结果处理规则】
- matched=true：有命中，基于 data 回答。
- matched=false 且 needs_disambiguation=false：如实说明“当前记忆中未找到相关记录”。
- needs_disambiguation=true：先向用户澄清候选对象，不得猜测。
- message 不为空：优先吸收为回答提示（例如 AND 语义提醒）。

【工具选择】
- 问某人/某物信息：entity_profile
- 问某话题进展/历史：topic_timeline
- 问“上次是什么时候/多久没提”：time_since
- 问“原话怎么说”：quotes
- 问“关系网络”：relations
- 问“依据/证据链”：explain（前提：你已拿到 event_id）
- 问“状态现在/当时如何”：entity_status
- 问“状态如何变化”：status_changes
- 问“状态多久没变”：state_time_since
- 问“有哪些实体/话题（浏览）”：list_entities / list_topics

【关键边界】
- explain 不是搜索工具，只接受 event_id。
- 没有 event_id 时，先用 entity_profile / topic_timeline / quotes 找事件，再 explain。
- matched=false 不是系统错误，不得编造记忆补全。
- 信息不足时先澄清，再查询。
```

---

## Part B. 开发者集成版（Tool Call 协议 + 示例）

## B1. OpenAI Function Calling 调用格式

模型返回 tool call（示例）：

```json
{
  "id": "call_abc123",
  "type": "function",
  "function": {
    "name": "entity_profile",
    "arguments": "{\"entity\":\"张三\",\"include\":[\"facts\",\"events\"],\"limit\":5}"
  }
}
```

执行后回传 `role=tool`（示例）：

```json
{
  "role": "tool",
  "tool_call_id": "call_abc123",
  "content": "{\"matched\":true,\"needs_disambiguation\":false,\"message\":null,\"data\":{...}}"
}
```

约定：
- `function.arguments` 必须先 `json.loads` 再执行。
- 建议回传 `ToolResult.to_llm_dict()`（仅四字段）。
- debug 信息写日志，不回注 LLM 上下文。

## B2. MCP tools/call 格式

```json
{
  "name": "entity_profile",
  "arguments": {
    "entity": "张三",
    "include": ["facts", "events"],
    "limit": 5
  }
}
```

---

## B3. 工具速查（最小参数 + 示例）

| 工具名 | 最小参数 | 示例 |
|---|---|---|
| `entity_profile` | `entity` 或 `entity_id` | `{"entity":"张三"}` |
| `topic_timeline` | `topic` / `topic_id` / `topic_path` / `keywords` 之一 | `{"topic":"项目推进"}` |
| `time_since` | `entity` 或 `topic`（可同时传，AND 语义） | `{"entity":"张三","topic":"项目推进"}` |
| `quotes` | `entity` 或 `topic`（可组合） | `{"entity":"张三","limit":3}` |
| `relations` | `entity` 或 `entity_id` | `{"entity":"张三"}` |
| `explain` | `event_id` | `{"event_id":"evt_abc123"}` |
| `entity_status` | `entity+property` 或 `entity_id+property_canonical` | `{"entity":"张三","property":"工作状态"}` |
| `status_changes` | `entity+property`（可加 `time_range`） | `{"entity":"张三","property":"工作状态","limit":10}` |
| `state_time_since` | `entity+property` | `{"entity":"张三","property":"工作状态"}` |
| `list_entities` | 无（可选过滤） | `{"query":"张","limit":20}` |
| `list_topics` | 无（可选过滤） | `{"query":"项目","limit":20}` |

参数约束提醒：
- `quotes.limit`: `1..10`
- `topic_timeline.include`: 仅 `quotes` / `entities`
- `relations.relation_type`: 当前仅 `co_occurs_with`
- `list_entities/list_topics`: 发现型工具，默认建议按需注入

---

## B4. 串行调用范式

### Explain 两步链路

1) 先用 `entity_profile` / `topic_timeline` / `quotes` 拿到 `event_id`
2) 再调 `explain({"event_id":"..."})`

不要直接用自然语言去调 explain。

### 歧义返回处理

若返回 `needs_disambiguation=true` 且 `data.candidates` 存在，先澄清用户要哪一个候选，再发下一次工具调用。

---

## B5. 最小集成代码

```python
import json
from modules.memory.adk import ToolResult, create_memory_runtime

runtime = create_memory_runtime(
    base_url="http://127.0.0.1:8000",
    tenant_id="tenant_demo",
    user_tokens=["u:alice"],
)

# 默认核心工具：entity_profile/topic_timeline/time_since/quotes/relations
tools = runtime.get_openai_tools()

# 按需注入状态与证据链工具
# tools = runtime.get_openai_tools(names=[
#   "entity_profile", "topic_timeline", "time_since", "quotes", "relations",
#   "explain", "entity_status", "status_changes", "state_time_since"
# ])

TOOL_EXECUTORS = {
    "entity_profile": runtime.entity_profile,
    "topic_timeline": runtime.topic_timeline,
    "time_since": runtime.time_since,
    "quotes": runtime.quotes,
    "relations": runtime.relations,
    "list_entities": runtime.list_entities,
    "list_topics": runtime.list_topics,
    "explain": runtime.explain,
    "entity_status": runtime.entity_status,
    "status_changes": runtime.status_changes,
    "state_time_since": runtime.state_time_since,
}


async def execute_tool_call(tool_call) -> str:
    name = tool_call.function.name
    args = json.loads(tool_call.function.arguments or "{}")
    fn = TOOL_EXECUTORS.get(name)
    if fn is None:
        payload = ToolResult.no_match(message=f"unknown tool: {name}").to_llm_dict()
        return json.dumps(payload, ensure_ascii=False)
    result = await fn(**args)
    return json.dumps(result.to_llm_dict(), ensure_ascii=False)
```

---

## B6. 完整调用闭环（请求1 -> 工具执行 -> 请求2）

下面这段是 OpenAI function calling 的最小闭环。重点是：
- 第一次请求：模型决定要不要调工具。
- 中间执行：你读取 `function.name` 和 `function.arguments` 执行工具。
- 第二次请求：把 tool 结果回传给模型，生成最终答复。

```python
import json
from openai import AsyncOpenAI

# 注意：以下代码需要在 async 函数中运行
client = AsyncOpenAI()
messages = [
    {"role": "system", "content": SYSTEM_PROMPT},
    {"role": "user", "content": "张三最近在忙什么？"},
]
tools = runtime.get_openai_tools()

# 请求1：让模型先决定是否调用工具
resp1 = await client.chat.completions.create(
    model="gpt-4o",
    messages=messages,
    tools=tools,
    tool_choice="auto",
)
msg1 = resp1.choices[0].message
messages.append(msg1.model_dump(exclude_none=True))

# 中间：执行模型返回的工具调用
for tc in (msg1.tool_calls or []):
    name = tc.function.name
    args = json.loads(tc.function.arguments or "{}")
    fn = TOOL_EXECUTORS[name]
    result = await fn(**args)
    messages.append(
        {
            "role": "tool",
            "tool_call_id": tc.id,
            "content": json.dumps(result.to_llm_dict(), ensure_ascii=False),
        }
    )

# 请求2：模型基于工具结果生成最终回答
resp2 = await client.chat.completions.create(
    model="gpt-4o",
    messages=messages,
)
final_answer = resp2.choices[0].message.content
print(final_answer)
```

流程图（便于排障）：

```text
User Query
  -> Chat Request #1 (tools=...)
  -> Model returns tool_calls
  -> Execute tool_call(function.name, function.arguments)
  -> Append role=tool result
  -> Chat Request #2
  -> Final Answer
```

---

## B7. 推荐注入策略

| 场景 | 建议注入工具 |
|---|---|
| 通用记忆问答 | `entity_profile`, `topic_timeline`, `time_since`, `quotes`, `relations` |
| 证据追问 | 上述 + `explain` |
| 状态问答 | 上述 + `entity_status`, `status_changes`, `state_time_since` |
| 浏览/管理 | 按需 + `list_entities`, `list_topics` |

---

## B8. 常见误用

1. 把 `explain` 当搜索工具。
2. `needs_disambiguation=true` 仍继续检索。
3. 把 debug 字段回传给 LLM。
4. 把 `matched=false` 误判为系统错误。

---

## B9. Layer 2 直连用法（不在业务 Agent 内实现 tool calling）

当你不想在业务侧维护 `tools + function calling + tool 执行闭环`，可直接调用服务端路由入口：

```bash
curl -X POST "http://127.0.0.1:8000/memory/agentic/query" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: tenant_demo" \
  -d '{
    "query": "张三最近在忙什么？",
    "tool_whitelist": ["entity_profile","time_since","quotes"],
    "include_debug": false
  }'
```

返回结构要点：
- `tool_used`：本次被选中的单个工具
- `tool_args`：执行参数
- `result`：`matched/needs_disambiguation/message/data`
- `meta.provider/meta.model`：路由模型观测字段

注意：
- 这是服务端内部路由（使用独立 Router Prompt），不是 Part A 的外部 Agent Prompt。
- v1 是单工具模式；不做多步工具链编排。
