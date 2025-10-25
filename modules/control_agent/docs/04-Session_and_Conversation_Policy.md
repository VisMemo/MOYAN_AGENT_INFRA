# 04. Session & Conversation Policy — 会话治理与模式切换

## 4.1 会话模型

- 回合型（short，默认）：一次请求在 COMPLETED/FAILED/awaiting_confirmation 结束；空闲 TTL（建议 600s）。
- 任务型（task）：运行期判定为 complex 时短时延长（更大 `tail_history_n` 与 TTL），完成/失败后重置。
- 强制重置：域切换、高风险前、Tail 超预算、策略变更。

```mermaid
stateDiagram-v2
  [*] --> Active
  Active --> Completed: success or failed
  Active --> AwaitConfirm: requires confirmation
  AwaitConfirm --> Active: approved or rejected
  Active --> Reset: domain switch or high risk or ttl
  Reset --> [*]
```

## 4.2 模式切换下的 Tail 选择规则（共享上下文窗口）

问题：统一上下文窗口下，simple → tool/complex 切换如何取 Tail？

建议规则（易实现且可预测）：

1) 基本策略：按“目标模式”的 `tail_history_n` 重新组装 Tail（以摘要为单位）。
- 例如：simple(2) → complex(8)，切换后 Tail 取“最近 8 轮摘要 + 当前卡片 + 本轮输入”；如不足 8 轮则全部可用摘要。
- 例如：tool(4) → simple(2)，切换后 Tail 取“最近 2 轮摘要 + 当前卡片（可选） + 本轮输入”。

2) 升级优先：当从 simple/tool 升至 complex 时，允许回溯更久历史（但仍以摘要计，不回贴原文）；不可突破 Tail 总预算。

3) 降级收敛：当从 complex 降为 simple/tool 时，按目标模式的较小 `history_n` 剪裁，避免长尾拖慢响应。

4) 检索卡片策略：
- 切换到 complex 或槽位缺失时，重新生成单卡片（合并去重），替换之前卡片；
- 升级时若已有卡片且信息仍有效，可复用；降级时通常可移除或缩短卡片。

5) KV 友好：切换只影响 Tail；Prefix 一律不动，保持字节级一致。

```mermaid
flowchart LR
  A[Current Mode] --> S[Mode simple tail_n 2]
  A --> T[Mode tool tail_n 3-4]
  A --> C[Mode complex tail_n 6-8]
  C --> R[reset run_id on complete or reset]
```

Tail 选择伪代码

```pseudo
function select_tail(history, target_mode):
  n = (target_mode=='simple'?2:(target_mode=='tool'?4:8))
  return summarize_last(history, n)
```

## 4.3 参数建议（起步）

- `session.ttl_seconds = 600`
- `tail.token_budget_ratio = 0.3`（Tail 占总上下文）
- `simple/tool/complex` 对应的 `tail_history_n = 2/4/8`（可调）
- `retrieval.topk = 8`, `card_token_budget = 500`

## 4.4 配置参考表（会话与 Tail）

| Key | Type | Default | 说明 |
| --- | --- | --- | --- |
| session.ttl_seconds | int | 600 | 空闲超时过期 |
| session.reset_on_domain_switch | bool | true | 域切换重置会话 |
| session.risk_reset | bool | true | 高风险动作前强制新会话 |
| tail.token_budget_ratio | number | 0.3 | Tail 预算占比 |
| simple.tail_history_n | int | 2 | simple 模式保留摘要轮数 |
| tool.tail_history_n | int | 4 | tool 模式保留摘要轮数 |
| complex.tail_history_n | int | 8 | complex 模式保留摘要轮数 |

示例配置（TOML）：

```toml
[session]
ttl_seconds = 600
reset_on_domain_switch = true
risk_reset = true

[tail]
token_budget_ratio = 0.3

[modes]
simple_tail_history_n = 2
tool_tail_history_n = 4
complex_tail_history_n = 8
```

会话治理伪代码：

```pseudo
function on_finish(session, result):
  if result.status in ['success','failed']:
    session.run_id = new_run()
  elif result.status == 'awaiting_confirmation':
    # keep same run_id
    pass

function on_switch_domain(session, new_domain):
  if config.reset_on_domain_switch:
    session.run_id = new_run()

function on_high_risk_gate(session):
  if config.risk_reset:
    session.run_id = new_run()
```
