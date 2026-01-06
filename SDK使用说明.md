# omem SDK 使用说明（开发者版）

> **版本信息**  
> - SDK 版本：v2.0.0+  
> - API 稳定性：`/ingest/dialog/v1` 和 `/retrieval/dialog/v2` 为 **GA（稳定）** 接口  
> - 最后更新：2025-01-05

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

# TKG 图查询（omem 特有能力）
timeline = mem.get_entity_timeline("Caroline")
for event in timeline:
    print(f"{event.timestamp}: {event.summary}")
```

---

## 初始化选项

```python
mem = Memory(
    endpoint="http://localhost:8000",  # 服务地址
    tenant_id="xiaomo",                # 必填：租户 ID
    api_key="sk-xxx",                  # 必填：API 密钥
    user_tokens=["xiaomo"],            # 可选：用户隔离 token（默认 [tenant_id]）
    memory_domain="dialog",            # 可选：记忆域（默认 "dialog"）
    timeout_s=30.0,                    # 可选：请求超时（默认 30 秒）
    auto_timestamp=True,               # 可选：自动添加时间戳（默认 True）
)
```

### auto_timestamp 选项

| `auto_timestamp` | 消息含时间戳 | 结果 |
|------------------|-------------|------|
| `True`（默认） | 否 | **自动生成当前时间** |
| `True` | 是 | 使用提供的时间戳 |
| `False` | 否 | `timestamp_iso = None` |
| `False` | 是 | 使用提供的时间戳 |

```python
# 默认启用自动时间戳
mem = Memory(endpoint="...", tenant_id="xiaomo", api_key="sk-xxx")

# 消息会自动带上当前时间
mem.add("conv-001", [
    {"role": "user", "content": "Hello"},  # timestamp_iso = "2026-01-06T12:00:00+00:00"
])

# 手动提供的时间戳优先
mem.add("conv-001", [
    {"role": "user", "content": "Hello", "timestamp": "2026-01-05T10:00:00Z"},
])

# 禁用自动时间戳（如果需要）
mem = Memory(endpoint="...", tenant_id="xiaomo", api_key="sk-xxx", auto_timestamp=False)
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
2) **on_session_close（窗口关闭/会话结束）** → `session.commit()` 并可选 `wait()`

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
                # 可选：等待服务端处理完成（最长60秒）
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

### 5.3 BYOK（用户自带模型）怎么用？（推荐做法）

先把边界说死：**BYOK 的模型 key 不进 Memory Server**。SDK 的职责是拿证据；“用什么模型生成最终回答”发生在你的 Agent 进程里。

推荐流程：
1) `retrieve_dialog_v2(..., with_answer=False)`：只取证据，不让服务端生成答案；  
2) 你用 BYOK 模型（OpenAI/OpenRouter/自建 OpenAI-compatible 等）在本地生成最终回答；  
3) （SaaS 模式）把 BYOK 的 `prompt_tokens/completion_tokens` 上报给控制面（已提供 SDK 侧 `LLMUsageReporter`）。

#### 5.3.1 Python 里复用我们现成的 LLMAdapter（LiteLLM）

本仓库提供了统一适配层（SDK 可直接复用）：
- `omem.build_llm_from_env()` / `omem.build_llm_from_config()`  
- `omem.LLMAdapter.generate(messages, response_format=None)`

- 它提供 `LLMAdapter.generate(messages, response_format=None)` 统一调用面；
- 内部用 LiteLLM 路由不同 provider；
- 支持自建 OpenAI-compatible：`LLM_BASE_URL + LLM_API_KEY + LLM_MODEL`。

最小示例（伪代码，重点是链路而不是 UI 细节）：

```python
from __future__ import annotations

from omem import LLMUsageReporter, MemoryClient, build_llm_from_env

client = MemoryClient(
    base_url="http://127.0.0.1:8000",
    tenant_id="demo_tenant",
    user_tokens=["user:42"],
    memory_domain="dialog",
    api_token="YOUR_APIK_TOKEN",  # 注意：这是产品 APIK，不是 BYOK key
)

res = client.retrieve_dialog_v2(
    query="我什么时候开会？",
    session_id="conv-001",
    topk=10,
    debug=True,
    with_answer=False,  # 关键：BYOK 不走服务端生成答案
)

evidence_lines = []
for it in (res.get("evidence_details") or []):
    txt = (it.get("text") or "").strip()
    if txt:
        evidence_lines.append(f"- {txt}")

evidence_block = "\\n".join(evidence_lines) or "- (no evidence)"

adapter = build_llm_from_env()
if adapter is None:
    raise RuntimeError("BYOK LLM not configured: set LLM_MODEL/LLM_API_KEY (and optional LLM_BASE_URL)")

messages = [
    {"role": "system", "content": "Answer the user's question using ONLY the provided evidence."},
    {"role": "user", "content": f"Question: 我什么时候开会？\\n\\nEvidence:\\n{evidence_block}"},
]
reporter = LLMUsageReporter(
    base_url="http://control-plane:9000",  # SaaS 控制面
    tenant_id="demo_tenant",
    api_key_id="api_key_id_optional",
    internal_key="YOUR_INTERNAL_KEY",  # 若未启用内部校验可省略
)

with reporter.context(request_id="req_byok_001", session_id="conv-001", stage="byok"):
    answer = adapter.generate(messages)
print(answer)
```

> 说明：如果你当前没有 SaaS 控制面，用量上报可以暂时跳过，BYOK 仍可正常使用。

#### 5.3.2 BYOK 环境变量最小配置（建议）

最小三件套（自建 OpenAI-compatible）：
- `LLM_BASE_URL`: 例如 `https://api.openai.com/v1` 或你的网关 `https://xxx/v1`
- `LLM_API_KEY`: 你的 BYOK key
- `LLM_MODEL`: 例如 `gpt-4o-mini`

如果你用特定 provider（让 LiteLLM 自动识别），也可以按 provider 的 env key 配：
- OpenAI：`OPENAI_API_KEY` + `OPENAI_MODEL`
- OpenRouter：`OPENROUTER_API_KEY` + `OPENROUTER_MODEL`
- DashScope/Qwen：`DASHSCOPE_API_KEY` + `QWEN_MODEL`
（完整支持列表见 `modules/memory/application/llm_adapter.py` 顶部注释）

#### 5.3.3 `with_answer=true` 与 BYOK 的关系（不要搞混）

- `with_answer=true`：让服务端在 `/retrieval/dialog/v2` 内部调用 LLM 生成答案；这属于“平台托管模型/服务端环境模型”，**不是 BYOK**。
- BYOK：服务端只返回证据；答案由你的 Agent 在本地用用户 key 生成。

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
3.  **Commit 异步性**: `commit()` 返回成功只代表"任务已接收"。如果紧接着就要检索刚写的内容，必须 `handle.wait()`。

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
  "commit_id": "uuid-idempotency-key",
  "cursor": { "base_turn_id": "t0007" } 
}
```

## 10. 状态接口
**GET /ingest/jobs/{job_id}**
```json
{
  "job_id": "job-123",
  "status": "COMPLETED", 
  "created_at": "...",
  "error": null
}
```
Status 枚举: `RECEIVED`, `STAGE2_RUNNING`, `STAGE2_FAILED`, `STAGE3_RUNNING`, `STAGE3_FAILED`, `PAUSED`, `COMPLETED`.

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
  "backend": "tkg"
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
  "debug": { ... }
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
