# omem SDK 使用说明（开发者版）

> **版本信息**  
> - SDK 版本：v2.0.0+  
> - API 稳定性：`/ingest/dialog/v1` 和 `/retrieval/dialog/v2` 为 **GA（稳定）** 接口  
> - 最后更新：2026-01-29

---

## Quick Start（30 秒上手）

```python
from omem import Memory

# 初始化
mem = Memory(
    endpoint="http://localhost:8000",
    tenant_id="xiaomo",           # 必填：租户/机器人 ID
    api_key="sk-xxx",             # 必填：API 密钥
)

# 写入对话（一行搞定，自动 commit）
mem.add("conv-001", [
    {"role": "user", "content": "明天和 Caroline 去西湖"},
    {"role": "assistant", "content": "好的，我记住了"},
])

# 搜索记忆
result = mem.search("我什么时候去西湖？")
if result:
    print(result.to_prompt())  # 格式化为 LLM 可用的字符串

# 结构化过滤（主题/标签/时间桶）
result = mem.search(
    "日本旅行进展",
    filters={
        "topic_path": ["travel/japan"],
        "tags": ["travel", "planning"],
        "time_bucket": ["2026", "2026-01"],
    },
)

# TKG 图查询（omem 特有能力）
timeline = mem.get_entity_timeline("Caroline")
for event in timeline:
    print(f"{event.timestamp}: {event.summary}")
```

---

## 两种写入模式

### 模式 1：一行搞定（推荐，80% 场景）

```python
# add() 内部自动 commit
mem.add("conv-001", [
    {"role": "user", "content": "Hello"},
    {"role": "assistant", "content": "Hi!"},
])
```

### 模式 2：显式 commit（需要批量控制时）

```python
# 使用 conversation() 获得精细控制
conv = mem.conversation("conv-001")
conv.add({"role": "user", "content": "第一句话"})
conv.add({"role": "assistant", "content": "回复"})
conv.add({"role": "user", "content": "第二句话"})
result = conv.commit()  # 一次性提交，减少图变更次数

# 或者使用 with 语句（退出时自动 commit）
with mem.conversation("conv-001") as conv:
    conv.add({"role": "user", "content": "Hello"})
    conv.add({"role": "assistant", "content": "Hi!"})
# 自动 commit
```

**为什么保留 commit？** 批量写入比逐条写入更高效，减少 TKG 图的变更次数。

---

## TKG 图查询（omem 特有能力）

omem 不仅是向量检索，还构建了**时空知识图谱 (TKG)**。这让你能做到：

```python
# 实体解析：找到对话中提到的人/地点
entity = mem.resolve_entity("Caroline")

# 实体时间线：按时间顺序列出 Caroline 参与的所有事件
events = mem.get_entity_timeline("Caroline")

# 结构化事件搜索
events = mem.search_events("开会", entities=["老板"])

# 时间范围查询
from datetime import datetime, timedelta
events = mem.get_events_by_time(
    start=datetime.now() - timedelta(days=7),
    end=datetime.now(),
)
```

**注意**：TKG API 在 tenant 级别操作，不受 `user_tokens` 隔离限制。

---

## 语义记忆 API（Beta）

> 当前 SDK 尚未封装 `/memory/v1/*` 语义端点（Phase 4）；若需要主题时间线，可直接调用 HTTP。

```python
import httpx

resp = httpx.post(
    "http://localhost:8000/memory/v1/topic-timeline",
    headers={"X-Tenant-ID": "xiaomo"},
    json={
        "topic": "日本旅行",
        "user_tokens": ["u:xiaomo"],
        "time_range": {"start": "2024-01-01"},
        "limit": 50,
    },
)
print(resp.json())
```

说明：
- `topic` 会尝试归一化为 `topic_path`（如 `travel/japan`）。
- 当无法归一化时，服务端会退化为 `retrieval/dialog/v2` 候选集 + 图查询（仍避免直接输出语义召回结果）。

```python
resp = httpx.post(
    "http://localhost:8000/memory/v1/entity-profile",
    headers={"X-Tenant-ID": "xiaomo"},
    json={
        "entity": "Alice",
        "user_tokens": ["u:xiaomo"],
        "facts_limit": 20,
        "relations_limit": 10,
        "events_limit": 10,
    },
)
print(resp.json())
```

```python
resp = httpx.post(
    "http://localhost:8000/memory/v1/quotes",
    headers={"X-Tenant-ID": "xiaomo"},
    json={
        "entity": "Alice",
        "user_tokens": ["u:xiaomo"],
        "limit": 20,
    },
)
print(resp.json())
```

```python
resp = httpx.post(
    "http://localhost:8000/memory/v1/relations",
    headers={"X-Tenant-ID": "xiaomo"},
    json={
        "entity": "Alice",
        "user_tokens": ["u:xiaomo"],
        "limit": 20,
        "time_range": {"start": "2026-01-01", "end": "2026-01-31"},
    },
)
print(resp.json())
```

```python
resp = httpx.post(
    "http://localhost:8000/memory/v1/time-since",
    headers={"X-Tenant-ID": "xiaomo"},
    json={
        "topic": "日本旅行",
        "user_tokens": ["u:xiaomo"],
        "limit": 50,
    },
)
print(resp.json())
```

```python
resp = httpx.post(
    "http://localhost:8000/memory/v1/explain",
    headers={"X-Tenant-ID": "xiaomo"},
    json={"event_id": "evt-123", "memory_domain": "dialog"},
)
print(resp.json())
```

说明：
- `POST /memory/v1/explain` 是面向 ADK/前端的“事件证据链”接口，输入明确 `event_id`，返回 `event/evidences/utterances/knowledge` 等结构化溯源信息。
- 可选传 `user_tokens` / `memory_domain` 以收紧 explain 的事件级作用域过滤；未传 `user_tokens` 时服务端会按 `tenant_id` 派生稳定值。
- 当前版本仅支持 `event_id`（确定性查询）；自然语言事件解析建议放在 Agentic ADK 层完成。

### ADK Layer 1 Runtime（开箱即用）

若你在 Agent 工程里直接调用语义工具，建议使用 `modules.memory.adk` 里的运行时封装（不再手写注入层）：

```python
from modules.memory.adk import create_memory_runtime

runtime = create_memory_runtime(
    base_url="http://localhost:8000",
    tenant_id="xiaomo",
    user_tokens=["u:xiaomo"],
)

async with runtime:
    res = await runtime.entity_profile(entity="Alice")
    print(res.to_llm_dict())
```

工具 schema 建议从代码导出，而不是手写：

```python
openai_tools = runtime.get_openai_tools()               # 默认 5 个核心工具
state_tools = runtime.get_openai_tools(names=["entity_status", "status_changes", "state_time_since"])
```

### Agentic Query API（Layer 2，单工具路由）

如果你不想在业务 Agent 内自己维护“LLM 路由 + tool_call 执行”闭环，可直接用服务端统一入口：

- `POST /memory/agentic/query`：自然语言 -> 选择一个工具并执行 -> 返回结构化 `ToolResult`
- `POST /memory/agentic/execute`：直接执行指定工具（适合你已有自定义 Planner 的场景）
- `GET /memory/agentic/tools`：导出 OpenAI/MCP 工具 schema

`/memory/agentic/query` 示例：

```python
import httpx

resp = httpx.post(
    "http://localhost:8000/memory/agentic/query",
    headers={"X-Tenant-ID": "xiaomo"},
    json={
        "query": "张三最近在忙什么？",
        # 可选：限制路由候选工具，降低误选
        "tool_whitelist": ["entity_profile", "time_since", "quotes"],
        "include_debug": False,
    },
    timeout=20.0,
)
print(resp.json())
```

响应关键字段：
- `tool_used`：本次实际执行的工具名（单工具 v1）
- `tool_args`：执行时的工具参数
- `result`：标准四字段（`matched/needs_disambiguation/message/data`）
- `meta`：路由元信息（provider、模型、耗时、是否产生 tool_call）

路由模型默认从配置读取（可按环境覆盖）：

```yaml
# modules/memory/config/memory.config.yaml
memory:
  llm:
    agentic_router:
      provider: openrouter
      model: google/gemini-2.5-flash-lite
```

可选环境覆盖：
- `MEMORY_AGENTIC_ROUTER_PROVIDER`
- `MEMORY_AGENTIC_ROUTER_MODEL`
- `MEMORY_AGENTIC_ROUTER_BASE_URL`

---

## 强类型返回值

SDK v2 返回强类型对象，支持 IDE 自动补全：

```python
result = mem.search("query")

# SearchResult 支持迭代和 bool 判断
if result:
    for item in result:
        print(item.text, item.score)

# 格式化为 Prompt
prompt_block = result.to_prompt(max_items=5)
```

---

## 文档结构

这份文档分两部分：
1) **"我在写 Agent 时怎么接入 SDK"**（面向开发者日常使用）  
2) **"SDK 背后到底发了什么 HTTP"**（面向排查/自研客户端/网关对接）

相关文档（交叉阅读）：
- 如果你不使用 SDK、需要直接对接 HTTP，请看 `开发者API 说明文档.md`。

## 架构概览

以下是 Agent、SDK 与服务端交互的数据流转图：

```mermaid
graph TD
    %% 定义样式：让图表看起来现代且区分度高
    classDef client fill:#e3f2fd,stroke:#1565c0,stroke-width:2px,color:#0d47a1
    classDef http fill:#fff3e0,stroke:#ef6c00,stroke-width:2px,stroke-dasharray: 5 5,color:#e65100
    classDef server fill:#f3e5f5,stroke:#7b1fa2,stroke-width:2px,color:#4a148c
    classDef storage fill:#e8f5e9,stroke:#2e7d32,stroke-width:2px,shape:cylinder,color:#1b5e20

    subgraph Client_Side [客户端 / Agent区域]
        direction TB
        User_Msg[消息 stream] -->|1. append| Buffer(SDK SessionBuffer)
        Buffer -->|2. commit| HTTP_Ingest
        User_Query[LLM 提问前] -->|3. retrieve| HTTP_Retrieval
    end

    subgraph Network_Boundary [HTTP 协议边界]
        HTTP_Ingest(POST /ingest/dialog/v1):::http
        HTTP_Retrieval(POST /retrieval/dialog/v2):::http
    end

    subgraph Server_Side [服务端处理管线]
        direction TB
        %% 写入链路 (异步)
        HTTP_Ingest -->|创建异步 Job| Stage2[Stage2: 校验与清洗]
        Stage2 --> Stage3[Stage3: 知识抽取]
        Stage3 -->|Entity/Relation| WR_Graph
        Stage3 -->|Vector| WR_Vector

        %% 检索链路 (同步)
        HTTP_Retrieval --> Mixer{混合检索路由}
        Mixer -->|Keywords| RD_Graph
        Mixer -->|Similarity| RD_Vector
        RD_Graph & RD_Vector --> Reranker[重排序 & 解释]
        Reranker -->|返回 Evidences| HTTP_Retrieval
    end

    subgraph Data_Layer [持久化存储]
        WR_Graph & RD_Graph --- DB_Graph[(TKG 图数据库)]:::storage
        WR_Vector & RD_Vector --- DB_Vector[(向量数据库)]:::storage
    end

    %% 应用样式
    class User_Msg,Buffer,User_Query client
    class Stage2,Stage3,Mixer,Reranker,WR_Graph,WR_Vector,RD_Graph,RD_Vector server
```

补充：Stage3 采用**统一抽取**（事件 + 知识同一次 LLM 输出），按 session 边界 + max_turns 分段并发，降低长会话阻塞与延迟。

## 目录
- **第一部分：Agent 集成与使用**
    - 1. 核心概念：turn / session / append / commit / retrieve
    - 2. 你应该把 SDK 放在 Agent 的哪里
    - 3. 最小可用集成（推荐模板）
    - 4. 写入：什么时候 append，什么时候 commit
    - 5. 检索：什么时候 retrieve，怎么把证据塞回上下文
    - 6. **异常与错误处理** (新增)
    - 7. 常见坑：重复写入、漏写入、并发、超时
- **第二部分：HTTP 协议（SDK 发的请求）**
    - 8. 统一请求头
    - 9. 写入接口：`POST /ingest/dialog/v1`
    - 10. 状态接口：`GET /ingest/jobs/{job_id}`
    - 11. 检索接口：`POST /retrieval/dialog/v2`
    - 12. curl 示例（用于快速验证服务端）
    - 13. 管理接口：`GET/PATCH /config`（内部配置）

---

# 第一部分：Agent 集成与使用

## 1. 核心概念：你在操作的“数据结构”是什么
你只需要记住 5 个词：

- `turn`：一条消息（用户一句话 / AI 一段回答 / tool 输出一段日志），都算一个 turn。
- `session`：一个对话窗口（一次 chat 会话），由 `session_id` 唯一标识。
- `append`：把每个 turn 追加到本地缓冲区（不立刻写远端）。
- `commit`：会话关闭（或你决定落盘）时，把“增量 turns”一次性提交到远端，触发 Stage2→Stage3 异步管线。
- `retrieve`：在 AI 回答前，拿用户问题去远端检索证据，回填到 prompt 上下文里。

**一句话总结（别绕弯子）：**  
你写 Agent 时，每个 turn 都 `append`；需要记忆检索时 `retrieve`；对话结束时 `commit`。

## 2. 你应该把 SDK 放在 Agent 的哪里
把 SDK 当成两个钩子（hooks）：

1) **on_message（每次收到用户/AI/tool 消息）** → `session.append_turn(...)`  
2) **on_session_close（窗口关闭/会话结束）** → `session.commit()`；如需确认写入完成，可调用 `handle.wait()` 轮询任务状态

检索则是第三个钩子：

3) **before_llm_call（准备调用 LLM 生成回答前）** → `client.retrieve_dialog_v2(...)`

## 3. 最小可用集成（推荐模板）
下面这段代码是你接到任何 Agent 框架里都能用的“骨架”：

```python
from __future__ import annotations
from omem import MemoryClient, OmemClientError

class MemoryHook:
    def __init__(self, *, base_url: str, tenant_id: str, user_id: str, session_id: str) -> None:
        self.client = MemoryClient(
            base_url=base_url,
            tenant_id=tenant_id,
            user_tokens=[f"user:{user_id}"],
            memory_domain="dialog",
        )
        # sync_cursor=True 很重要，防止进程重启后重复写入
        self.session = self.client.session(session_id=session_id, sync_cursor=True)

    def on_user_message(self, text: str) -> None:
        self.session.append_turn(role="user", text=text)

    def on_assistant_message(self, text: str) -> None:
        self.session.append_turn(role="assistant", text=text)

    def retrieve_evidence(self, query: str, *, topk: int = 30) -> list[str]:
        try:
            resp = self.client.retrieve_dialog_v2(
                query=query,
                session_id=self.session.session_id,
                topk=topk,
                with_answer=False,
                backend="tkg"
            )
            # 简单处理：只返回文本列表
            return [str(e.get("text") or "") for e in (resp.get("evidence_details") or []) if str(e.get("text") or "").strip()]
        except Exception as e:
            # 检索失败不应阻断对话，记录日志并返回空
            print(f"Retrieval warning: {e}")
            return []

    def on_session_close(self) -> None:
        try:
            handle = self.session.commit()
            if handle.job_id:
                # 可选：轮询任务完成（最长60秒）
                handle.wait(timeout_s=60)
        except OmemClientError as e:
            print(f"Commit failed: {e}")

    def close(self) -> None:
        self.client.close()
```

## 4. 写入：每一句话、每一个 turn，为什么要 append？
### 4.1 为什么每条消息都要 append
我们保证 Stage2/Stage3 看到的是“完整的会话增量”。
- 只传用户话：抽取缺上下文。
- 只传 AI 回复：检索无法对齐意图。

### 4.2 append 到哪里
`SessionBuffer`（本地内存缓冲）。**不会**立刻发网络请求。

### 4.3 什么时候 commit
推荐：**会话结束时 commit 一次**。
不推荐：每轮对话都 commit（性能差，容易产生碎片知识）。

## 5. 检索：什么时候 retrieve？
### 5.1 正确时机
LLM 生成回答**之前**。

### 5.2 证据怎么用
SDK 返回原始 JSON。Agent 需要把 evidence 拼成 Prompt 字符串：
```
【Memory Evidence】
1) [Score:0.82] 上次用户说他住在北京朝阳区...
2) [Score:0.79] 用户偏好使用 Python...
```

### 5.3 BYOK（用户自带模型）怎么用？（服务端托管）

先把边界说死：**SDK 不携带 BYOK 明文 key，也不在请求里指定 provider**。  
BYOK 的 provider/model 由「控制面绑定」决定，服务端在 Stage2/Stage3/with_answer 时按绑定使用。

#### 5.3.1 SDK 侧要带什么？（答案：只带 API Token）
你只需要像平时一样调用 SDK，保证请求头里有：
- `Authorization: Bearer <api_token>`（或 `X-API-Token` 兼容头）
- `X-Tenant-ID: <tenant_id>`

SDK **不会**也**不允许**传 `provider` / `api_key` / `model` 等 BYOK 字段。  
服务端通过 `api_token -> api_key_id` 解析绑定关系后决定走哪个 provider。

#### 5.3.2 如何指定 provider？（控制面绑定，不在 SDK）
控制面需要完成三件事（一次性配置）：
1) 创建 Credential：`provider + secret`（如 openai/qwen/deepseek 等）
2) 创建 Profile：`provider + model + params`
3) 绑定 `tenant_id + api_key_id` → `active_profile_id + active_credential_id`（状态 active）

**SDK 只负责携带 api_token**；切换 provider 只需要在控制面改绑定，无需改 SDK。

#### 5.3.3 `with_answer=true` 与 BYOK 的关系
- `with_answer=true`：服务端会调用 LLM 生成答案；**若存在 BYOK 绑定则用 BYOK，否则回落平台托管模型**。
- `with_answer=false`：服务端只返回证据；你可以在本地用任意模型生成答案（这是“自管 BYOK”的模式，不影响服务端 BYOK）。

#### 5.3.4 本地开发 / 无控制面怎么跑（可选）
没有 SaaS 控制面时，可以用服务端内置的 BYOK Registry（sqlite）模拟绑定：
- 环境变量：`BYOK_MASTER_KEY`（或 `BYOK_FERNET_KEYS`）、`MEMORY_BYOK_REGISTRY_DB_PATH`
- 通过 `modules/memory/byok_control` 初始化 Credential/Profile/Binding
这一步是服务端侧初始化，**仍然不在 SDK 中传密钥**。

## 6. 异常与错误处理 (New)
SDK 的设计哲学是 **"Fail Loudly"**（明确报错），但在 Agent 中你应该根据场景决定策略。

### 6.1 常见异常
- `OmemAuthError`: Token 无效或过期（HTTP 401）。
- `OmemForbiddenError`: Scope 权限不足（HTTP 403）。
- `OmemQuotaExceededError`: 配额超限（HTTP 402）。
- `OmemRateLimitError`: 触发限流（HTTP 429，含 Retry-After）。
- `OmemServerError`: 服务端繁忙/异常（HTTP 5xx）。
- `OmemValidationError`: 输入数据格式错误（HTTP 400/422）。

### 6.2 建议策略
- **检索失败 (Critical Path)**: `try...except` 捕获所有异常，**降级为"无记忆对话"**。不要因为记忆服务挂了导致 Agent 无法回复。
- **Commit 失败 (Background Path)**: 记录 Error 日志，可选重试。但这不影响当前对话反馈。
- **SDK 默认重试**：对 `429/503/504` 做有限重试（指数退避 + Retry-After）；需要自定义可传入 `RetryConfig`。

## 7. 常见坑
1.  **重复写入**: 进程重启后 SDK 不知道上次写到哪了。**解决**: `client.session(..., sync_cursor=True)`。
2.  **漏写入**: 忘记 append `assistant` 的回复。
3.  **Commit 异步性**: `commit()` 返回成功只代表“任务已接收”。如需等待写入完成，请用 `handle.wait()`（内部轮询 `/ingest/jobs/{job_id}`）。

---

# 第二部分：HTTP 协议（SDK 发的请求）

> 这一节面向排查、网关对接与多语言实现。

## 8. 统一请求头 (Headers)
每个请求都包含：
- `X-Tenant-ID: <tenant_id>`（SDK 默认携带；SaaS 网关可能忽略）
- `Authorization: Bearer <api_token>`（推荐，SaaS 标准）
- `X-API-Token: <api_token>`（兼容旧服务端，可选）
- `X-Request-ID: req_xxx`（SDK 自动生成，用于链路追踪）
- `Content-Type: application/json`

## 9. 写入接口：POST /ingest/dialog/v1
**URL**: `{base_url}/ingest/dialog/v1`

**Body 核心字段**:
```json
{
  "session_id": "conv-001",
  "user_tokens": ["user:42"],
  "memory_domain": "dialog",
  "turns": [
    {
      "turn_id": "t0001",
      "role": "user",
      "text": "我明天上午10点开会",
      "timestamp_iso": "2025-01-01T10:00:00Z"
    }
  ],
  "client_meta": {
    "client_tz": "Asia/Shanghai",
    "client_clock_source": "device",
    "import_mode": false,
    "overwrite_existing": false,
    "llm_mode": "byok|platform",
    "llm_provider": "openai|anthropic|azure|...",
    "llm_model": "gpt-4o-mini|claude-3.5-sonnet|...",
    "llm_api_key": "<llm_api_key>",
    "llm_base_url": "<optional_base_url>"
  },
  "commit_id": "uuid-idempotency-key",
  "cursor": { "base_turn_id": "t0007" } 
}
```
说明：
- `client_meta.llm_*` 传入时，服务端优先使用请求中的 LLM 配置（视为 BYOK）；未提供则走平台默认配置。
- `client_meta.overwrite_existing=true` 可强制覆盖同 `session_id` 的历史写入，便于重跑与纠错；建议配合新的 `commit_id` 使用。
- `POST /ingest/dialog/v1` 始终快速返回 `202 Accepted`，仅表示“任务已接收”；Stage2/Stage3 在服务端异步执行。
- `wait=true` 同步等待语义已取消（会返回 `400 wait_not_supported`）。如需确认完成，请轮询 `GET /ingest/jobs/{job_id}`（SDK 的 `handle.wait()` 已封装）。
- `POST /ingest/jobs/execute` 为内部兼容接口（仅 admin/signed），仅用于手动触发入队，不对外推荐。

## 10. 状态接口
**GET /ingest/jobs/{job_id}**
```json
{
  "job_id": "job-123",
  "session_id": "conv-001",
  "status": "COMPLETED",
  "attempts": { "stage2": 1, "stage3": 1 },
  "next_retry_at": null,
  "last_error": null,
  "metrics": { "stage2_ms": 120, "stage3_ms": 450 },
  "server_received_at_utc": "2025-01-01T02:00:05+00:00",
  "clock_skew_s": 5.0,
  "time_quality": "trusted"
}
```
Status 枚举: `RECEIVED`, `STAGE2_RUNNING`, `STAGE2_FAILED`, `STAGE3_RUNNING`, `STAGE3_FAILED`, `PAUSED`, `COMPLETED`.

**GET /ingest/sessions/{session_id}**
```json
{
  "session_id": "conv-001",
  "latest_job_id": "job-123",
  "latest_status": "COMPLETED",
  "cursor_committed": "t0007",
  "time_quality_summary": "trusted"
}
```

## 11. 检索接口：POST /retrieval/dialog/v2
**URL**: `{base_url}/retrieval/dialog/v2`

**Body**:
```json
{
  "tenant_id": "demo_tenant",
  "user_tokens": ["user:42"],
  "query": "我什么时候开会？",
  "topk": 30,
  "with_answer": false,
  "backend": "tkg",
  "client_meta": {
    "llm_mode": "byok|platform",
    "llm_provider": "openai|anthropic|azure|...",
    "llm_model": "gpt-4o-mini|claude-3.5-sonnet|...",
    "llm_api_key": "<llm_api_key>",
    "llm_base_url": "<optional_base_url>"
  }
}
```

**Response (完整 Schema)**:
```json
{
  "strategy": "dialog_v2",
  "query": "我什么时候开会？",
  "evidence": ["conv-001_t0001"],
  "evidence_details": [
    {
      "text": "用户提到明天上午10点有会议",
      "score": 0.88,
      "source": "E_vec",
      "timestamp": "2025-01-01T10:00:00Z"
    }
  ],
  "answer": null,  // 如果 with_answer=true，这里会有 AI 总结
  "debug": { ... },
  "usage": {
    "total": { "prompt_tokens": 120, "completion_tokens": 40, "total_tokens": 160, "cost_usd": null },
    "llm": { "prompt_tokens": 80, "completion_tokens": 40, "total_tokens": 120, "cost_usd": null },
    "embedding": { "prompt_tokens": 40, "completion_tokens": 0, "total_tokens": 40, "cost_usd": null },
    "billable": true
  }
}
```
说明：
- `client_meta.llm_*` 传入时，`with_answer=true` 将优先走请求中的 LLM 配置；未提供则走平台默认配置。
- `usage` 为请求级回执（聚合统计），`debug=true` 时可能包含 `usage.details`。
- 若底层为 OpenRouter，会使用 `/api/v1/generation` 拉取真实 cost，回填 `usage.cost_usd`。
- 若仅命中证据且未能回链 Event，`evidence_details` 将返回 `unmapped_to_event=true`，此类条目可能没有 `event_id`，但仍可用于回放/QA。

**`evidence_details` 字段（dialog_v2 完整说明）**：
- `event_id`：逻辑事件 ID（对标 benchmark）；未映射时可能为 `null`。
- `tkg_event_id`：TKG 事件 ID（存在则用于 explain）。
- `score`：融合后的最终分数。
- `source`：主来源（如 `event_search` / `fact_search` / `reference_trace` / `event_search_event_vec` / `event_search_utterance_vec` / `utterance_search_unmapped`）。
- `text`：证据文本（短摘要或原句片段）。
- `timestamp`：证据时间（ISO 字符串）。
- `_base_score`：主路召回得分（未开启时可能为 `null`）。
- `_recency_score`：时间新鲜度加权（未开启时可能为 `null`）。
- `_multi_bonus`：多路命中加成（0~4）。
- `sources`：命中的路由集合（如 `["graph","vec","knowledge"]`）。
- `route_scores`：各路得分明细 `{graph, vec, knowledge, entity, time}`。
- `tkg_explain`：当 `tkg_explain=true` 时返回图解释 bundle（含 `event/entities/places/timeslices/evidences/utterances/knowledge`）。
- `unmapped_to_event`：仅“未映射证据”返回 `true`。
- `evidence_id`/`utterance_id`：未映射证据的原始索引 ID（可回放）。

**未映射证据示例**（仅在 `event_id/tkg_event_id` 缺失时出现）：
```json
{
  "event_id": null,
  "tkg_event_id": null,
  "score": 0.72,
  "source": "utterance_search_unmapped",
  "text": "……",
  "timestamp": "2025-01-01T10:00:00Z",
  "unmapped_to_event": true,
  "evidence_id": "utt-1",
  "utterance_id": "utt-1"
}
```

## 12. curl 示例
可以直接复制验证：

### 12.1 写入
```bash
curl -sS -X POST "http://127.0.0.1:8000/ingest/dialog/v1" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: demo_tenant" \
  -d '{
    "session_id":"conv-001",
    "user_tokens":["user:42"],
    "memory_domain":"dialog",
    "turns":[{"turn_id":"t0001","role":"user","text":"你好"}],
    "commit_id":"demo-commit-001",
    "cursor":{"base_turn_id":null}
  }'
```

### 12.2 检索
```bash
curl -sS -X POST "http://127.0.0.1:8000/retrieval/dialog/v2" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: demo_tenant" \
  -d '{
    "tenant_id":"demo_tenant",
    "user_tokens":["user:42"],
    "memory_domain":"dialog",
    "run_id":"conv-test",
    "query":"你好",
    "strategy":"dialog_v2",
    "topk":5
  }'
```

## 13. 管理接口：GET/PATCH /config（内部配置）

用于查看与热更新核心配置；`GET /config` 会返回 `hot_update.paths`，明确哪些字段支持热更新。

### 13.1 配置读取
```bash
curl -sS -X GET "http://127.0.0.1:8000/config" \
  -H "X-Tenant-ID: demo_tenant"
```

### 13.2 批量热更新
```bash
curl -sS -X PATCH "http://127.0.0.1:8000/config" \
  -H "Content-Type: application/json" \
  -H "X-Tenant-ID: demo_tenant" \
  -d '{
    "search": {
      "rerank": { "alpha_vector": 0.4, "beta_bm25": 0.3, "gamma_graph": 0.2, "delta_recency": 0.1 },
      "scoping": { "default_scope": "domain", "fallback_order": ["session","domain","user"] }
    },
    "graph": { "max_hops": 2 }
  }'
```

## 14. 状态记忆（Phase 3 / Beta）

> 说明：以下接口用于读取 **State 更新链** 的结果（当前/历史变化），不属于稳定 GA；适合内网或白名单场景。

```bash
curl -sS -X POST "http://127.0.0.1:8000/memory/state/current" \
  -H "X-Tenant-ID: demo_tenant" \
  -H "Content-Type: application/json" \
  -d '{"subject_id":"entity-123","property":"job_status"}'
```

```bash
curl -sS -X POST "http://127.0.0.1:8000/memory/state/at_time" \
  -H "X-Tenant-ID: demo_tenant" \
  -H "Content-Type: application/json" \
  -d '{"subject_id":"entity-123","property":"job_status","t_iso":"2026-01-01T10:00:00Z"}'
```

```bash
curl -sS -X POST "http://127.0.0.1:8000/memory/state/changes" \
  -H "X-Tenant-ID: demo_tenant" \
  -H "Content-Type: application/json" \
  -d '{"subject_id":"entity-123","property":"job_status","start_iso":"2026-01-01T00:00:00Z","end_iso":"2026-01-31T00:00:00Z"}'
```

what‑changed / time‑since：

```bash
curl -sS -X POST "http://127.0.0.1:8000/memory/state/what-changed" \
  -H "X-Tenant-ID: demo_tenant" \
  -H "Content-Type: application/json" \
  -d '{"subject_id":"entity-123","property":"job_status","limit":20}'
```

```bash
curl -sS -X POST "http://127.0.0.1:8000/memory/state/time-since" \
  -H "X-Tenant-ID: demo_tenant" \
  -H "Content-Type: application/json" \
  -d '{"subject_id":"entity-123","property":"job_status"}'
```

Pending 审批（管理员/白名单）：

```bash
curl -sS -X POST "http://127.0.0.1:8000/memory/state/pending/list" \
  -H "X-Tenant-ID: demo_tenant" \
  -H "Content-Type: application/json" \
  -d '{"status":"pending","limit":20}'
```

```bash
curl -sS -X POST "http://127.0.0.1:8000/memory/state/pending/approve" \
  -H "X-Tenant-ID: demo_tenant" \
  -H "Content-Type: application/json" \
  -d '{"pending_id":"pstate-xxx","apply":true,"note":"confirmed"}'
```

```bash
curl -sS -X POST "http://127.0.0.1:8000/memory/state/pending/reject" \
  -H "X-Tenant-ID: demo_tenant" \
  -H "Content-Type: application/json" \
  -d '{"pending_id":"pstate-xxx","note":"invalid"}'
```

## 15. API 列表：GET /api/list

用于“自发现”当前服务端暴露的端点清单（按业务域分类）。默认只返回对外端点；内部/管理端点需要 `include_internal=true` 且调用方具备 `memory.admin`（或服务端关闭鉴权）才会返回。

```bash
curl -sS "http://127.0.0.1:8000/api/list" \
  -H "X-Tenant-ID: demo_tenant"
```

按业务域过滤：

```bash
curl -sS "http://127.0.0.1:8000/api/list?category=search" \
  -H "X-Tenant-ID: demo_tenant"
```

## 16. 图谱维护（管理员）

如需构建实体共现关系（`CO_OCCURS_WITH`），可调用图谱管理端点（需 `memory.admin` 或签名）：

```bash
curl -sS -X POST "http://127.0.0.1:8000/graph/v0/admin/build_cooccurs" \
  -H "X-Tenant-ID: demo_tenant" \
  -H "Content-Type: application/json" \
  -d '{"min_weight":1,"mode":"event"}'
```

`mode` 说明：
- `timeslice`：基于 TimeSlice 覆盖聚合共现  
- `event`：基于 Event 共现聚合  

更多细节见 `开发者API 说明文档.md`。
