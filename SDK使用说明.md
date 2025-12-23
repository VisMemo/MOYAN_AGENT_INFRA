# omem SDK 使用说明（开发者版）

这份文档分两部分：
1) “我在写 Agent 时怎么接入 SDK”（面向开发者日常使用）  
2) “SDK 背后到底发了什么 HTTP”（面向排查/自研客户端/网关对接）

## 目录
- 第一部分：Agent 集成与使用
  - 1. 核心概念：turn / session / append / commit / retrieve
  - 2. 你应该把 SDK 放在 Agent 的哪里
  - 3. 最小可用集成（推荐模板）
  - 4. 写入：什么时候 append，什么时候 commit
  - 5. 检索：什么时候 retrieve，怎么把证据塞回上下文
  - 6. 常见坑：重复写入、漏写入、并发、超时
- 第二部分：HTTP 协议（SDK 发的请求）
  - 7. 统一请求头
  - 8. 写入接口：`POST /ingest/dialog/v1`
  - 9. 状态接口：`GET /ingest/jobs/{job_id}` / `GET /ingest/sessions/{session_id}`
  - 10. 检索接口：`POST /retrieval/dialog/v2`
  - 11. curl 示例（用于快速验证服务端）

---

# 第一部分：Agent 集成与使用

## 1. 核心概念：你在操作的“数据结构”是什么
你只需要记住 5 个词：

- `turn`：一条消息（用户一句话 / AI 一段回答 / tool 输出一段日志），都算一个 turn。
- `session`：一个对话窗口（一次 chat 会话），由 `session_id` 唯一标识。
- `append`：把每个 turn 追加到本地缓冲区（不立刻写远端）。
- `commit`：会话关闭（或你决定落盘）时，把“增量 turns”一次性提交到远端，触发 Stage2→Stage3 异步管线。
- `retrieve`：在 AI 回答前，拿用户问题去远端检索证据，回填到 prompt 上下文里。

一句话总结（别绕弯子）：  
你写 Agent 时，每个 turn 都 `append`；需要记忆检索时 `retrieve`；对话结束时 `commit`。

## 2. 你应该把 SDK 放在 Agent 的哪里
把 SDK 当成两个钩子（hooks）：

1) **on_message（每次收到用户/AI/tool 消息）** → `session.append_turn(...)`  
2) **on_session_close（窗口关闭/会话结束）** → `session.commit()` 并可选 `wait()`

检索则是第三个钩子：

3) **before_llm_call（准备调用 LLM 生成回答前）** → `client.retrieve_dialog_v2(...)`

## 3. 最小可用集成（推荐模板）
下面这段代码是你接到任何 Agent 框架里都能用的“骨架”：你只需要把 `on_user_message` / `on_assistant_message` / `generate_reply` 接到你现有的消息流上即可。

```python
from __future__ import annotations

from omem import MemoryClient


class MemoryHook:
    def __init__(self, *, base_url: str, tenant_id: str, user_id: str, session_id: str) -> None:
        self.client = MemoryClient(
            base_url=base_url,
            tenant_id=tenant_id,
            user_tokens=[f"user:{user_id}"],
            memory_domain="dialog",
        )
        self.session = self.client.session(session_id=session_id, sync_cursor=True)

    def on_user_message(self, text: str) -> None:
        self.session.append_turn(role="user", text=text)

    def on_assistant_message(self, text: str) -> None:
        self.session.append_turn(role="assistant", text=text)

    def retrieve_evidence(self, query: str, *, topk: int = 30, task: str = "GENERAL") -> dict:
        return self.client.retrieve_dialog_v2(
            query=query,
            session_id=self.session.session_id,
            topk=topk,
            task=task,
            with_answer=False,  # 默认不让服务端做 QA，仅取证据
            backend="tkg",
            tkg_explain=True,
        )

    def on_session_close(self) -> None:
        handle = self.session.commit()
        if handle.job_id:
            handle.wait(timeout_s=60)

    def close(self) -> None:
        self.client.close()
```

## 4. 写入：每一句话、每一个 turn，为什么要 append？append 到哪？
### 4.1 为什么每条消息都要 append
因为我们要保证 Stage2/Stage3 看到的是“完整的会话增量”，否则会出现两类垃圾问题：
- 你只传用户话，不传 AI 回复：抽取会缺上下文，知识质量差。
- 你只传 AI 回复，不传用户话：检索时很难对齐问题意图。

### 4.2 append 到哪里
append 到 SDK 的 `SessionBuffer`（本地内存缓冲），并不会立刻写远端：
- 你调用：`session.append_turn(role=..., text=...)`
- SDK 会把它放进 `session._turns`（缓冲区）

### 4.3 什么时候 commit
推荐：**会话结束时 commit 一次**（窗口关闭/对话完结/你判定“该落盘”）。

不推荐：每轮对话都 commit。  
原因：写入成本、抽取成本、建图成本都会被你打爆，而且还更容易出现“半成品写入”的可见性问题。

## 5. 检索：什么时候 retrieve？retrieve 到的证据怎么用？
### 5.1 正确的时机：在 LLM 生成回答之前
典型链路是：
1) 收到用户消息 → append user turn  
2) 调 `retrieve_dialog_v2(query=用户问题)` 拿证据  
3) 把证据拼进 prompt（例如 system 里追加一段“记忆证据”）  
4) 调你自己的 LLM 生成回答  
5) append assistant turn

### 5.2 证据怎么塞回上下文
SDK 返回的是原始 JSON。你在 Agent 里只做一件事：把 evidence 文本拼成可读块。

建议格式（示例）：  
```
【Memory Evidence】
1) (score=0.82) ...evidence text...
2) (score=0.79) ...evidence text...
```

> 注意：这一步是 Agent 侧的 prompt 工程，不是 SDK 的职责；SDK 只负责把证据“稳定拿回来”。  

## 6. 常见坑（别再踩）
### 6.1 重复写入
根因：重启进程后本地不知道服务端 cursor。  
解决：`client.session(..., sync_cursor=True)`，启动时同步 cursor。

### 6.2 漏写入
根因：你只在用户消息 append，没有 append assistant/tool。  
解决：把“消息总线”上所有入站/出站都挂钩。

### 6.3 你以为 commit 完了，其实只是排队了
`commit()` 返回的是异步 job。  
需要强一致时调用 `handle.wait()`，否则你检索可能暂时搜不到刚写入的内容。

---

# 第二部分：HTTP 协议（SDK 发的请求）

> 这一节不是要你手写 HTTP，而是为了：排查、网关对接、或你未来用别的语言重写 SDK。

## 7. 统一请求头（Headers）
SDK 会在每个请求上带：
- `X-Tenant-ID: <tenant_id>`（必填）
- `X-API-Token: <api_token>`（可选，如果你的服务端做鉴权）

说明：
- `tenant_id` 是租户维度（隔离/计费/治理）。\n+- `user_tokens` 在请求体里，用于 user 级隔离（一个用户可多个 token/标签）。

## 8. 写入接口：`POST /ingest/dialog/v1`
### 8.1 URL
`POST {base_url}/ingest/dialog/v1`

### 8.2 Body（核心字段）
```json
{
  "session_id": "conv-001",
  "user_tokens": ["user:42"],
  "memory_domain": "dialog",
  "turns": [
    {
      "turn_id": "t0001",
      "role": "user",
      "name": "张三",
      "timestamp_iso": "2025-01-01T10:00:00Z",
      "text": "我明天上午10点开会",
      "attachments": null,
      "meta": null
    }
  ],
  "commit_id": "uuid-or-your-idempotency-key",
  "cursor": { "base_turn_id": "t0007" },
  "client_meta": {
    "stage2_strict": false,
    "stage2_skip_llm": false,
    "stage3_extract": true
  }
}
```

### 8.3 响应
```json
{ "job_id": "..." }
```

## 9. 状态接口
### 9.1 `GET /ingest/jobs/{job_id}`
返回（示意）：\n+- `status`: `STAGE2_RUNNING|STAGE3_RUNNING|COMPLETED|...`\n+- `last_error`: 失败原因\n+- `next_retry_at`: 自动重试时间\n+
### 9.2 `GET /ingest/sessions/{session_id}`
返回（示意）：\n+- `cursor_committed`: 服务端已确认的最大 `turn_id`

## 10. 检索接口：`POST /retrieval/dialog/v2`
### 10.1 URL
`POST {base_url}/retrieval/dialog/v2`

### 10.2 Body（核心字段）
```json
{
  "tenant_id": "demo_tenant",
  "user_tokens": ["user:42"],
  "memory_domain": "dialog",
  "run_id": "conv-001",
  "query": "我什么时候开会？",
  "strategy": "dialog_v2",
  "topk": 30,
  "task": "L2",
  "debug": false,
  "with_answer": false,
  "backend": "tkg",
  "tkg_explain": true,
  "entity_hints": null,
  "time_hints": null
}
```

### 10.3 响应
返回为 JSON（证据列表 + 分数 + explain 等）。SDK 不做二次封装，直接透传。

## 11. curl 示例（用于快速验证服务端）
### 11.1 写入
```bash
curl -sS -X POST "http://127.0.0.1:8000/ingest/dialog/v1" \\
  -H "Content-Type: application/json" \\
  -H "X-Tenant-ID: demo_tenant" \\
  -d '{
    "session_id":"conv-001",
    "user_tokens":["user:42"],
    "memory_domain":"dialog",
    "turns":[{"turn_id":"t0001","role":"user","name":null,"timestamp_iso":null,"text":"你好","attachments":null,"meta":null}],
    "commit_id":"demo-commit-001",
    "cursor":{"base_turn_id":null},
    "client_meta":null
  }'
```

### 11.2 检索
```bash
curl -sS -X POST "http://127.0.0.1:8000/retrieval/dialog/v2" \\
  -H "Content-Type: application/json" \\
  -H "X-Tenant-ID: demo_tenant" \\
  -d '{
    "tenant_id":"demo_tenant",
    "user_tokens":["user:42"],
    "memory_domain":"dialog",
    "run_id":"conv-001",
    "query":"你好",
    "strategy":"dialog_v2",
    "topk":30,
    "task":"GENERAL",
    "debug":false,
    "with_answer":false,
    "backend":"tkg",
    "tkg_explain":true
  }'
```
