# 07. Safety & Observability — 安全与可观测

## 7.1 安全（审批/风险）

- 风险评估：在 plan 之后、执行之前；高风险设备/策略命中时 `requires_confirmation=true`。
- 确认 Gate：`awaiting_confirmation` 状态；用户批准后继续；拒绝则失败或回退。
- 强制重置：高风险动作前新会话（新 run_id）。

## 7.2 可观测（结构化日志/指标/追踪）

- 统一事件名：`control.retrieve/plan/assess/confirm/execute/finish`。
- 统一字段：`event/module/entity/verb/status/latency_ms/trace_id`。
- 指标建议：误路由率、回退率、确认率、执行成功率、端到端延迟/成本、KV 复用比（prefix/tail）。

```mermaid
sequenceDiagram
  participant SM as StateMachine
  participant M as Metrics
  SM->>M: control.retrieve latency trace
  SM->>M: control.plan
  SM->>M: control.assess risk
  SM->>M: control.confirm awaiting
  SM->>M: control.execute per action
  SM->>M: control.finish status
```

结构化日志示例

```json
{
  "event": "control.execute",
  "module": "control_agent",
  "entity": "device",
  "verb": "turn_on",
  "status": "success",
  "latency_ms": 132,
  "trace_id": "x-12345"
}
```
