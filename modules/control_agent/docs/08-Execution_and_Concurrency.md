# 08. Execution & Concurrency — 执行与同层并行

## 8.1 执行编排

- tool/complex 模式执行流程：`plan → assess → (confirm?) → execute`。
- 执行器（ExecutionOrchestrator）：按层（layer）聚合，支持同层并行 + 超时/重试/失败短路（后续增强）。

```mermaid
flowchart TB
  P[Plan Actions] --> L1[Group By Layer]
  L1 --> PAR[Parallel Per Layer]
  PAR --> WR[Write Results]
```

执行器伪代码

```pseudo
function execute(plan, device_port, concurrency):
  results = []
  for layer in topological_layers(plan.actions):
    tasks = []
    for action in actions_in(layer):
      tasks.append(async_execute(device_port, action))
    layer_results = gather_with_limits(tasks, concurrency)
    if any_failed(layer_results):
      return short_circuit(results + layer_results)
    results += layer_results
  return results
```

## 8.2 同层并发的边界

- 仅同层并发；跨层仍按拓扑序。
- 限流、超时、重试、回退在适配器/执行器层实现；领域层保持纯净。
- 高风险动作优先串行 + 确认 Gate。

## 8.3 失败处理

- 任何关键动作失败可短路返回；保留已完成动作结果。
- 复杂模式可选择回退策略（可选实现）。

## 8.4 并发、限流与熔断策略清单

- 并发（同层）：`max_parallel_per_layer` 控制同层并行度，默认 4。
- 超时：`action_timeout_ms` 每个动作超时，超时计入失败率。
- 重试：`retry.max_attempts` + `retry.backoff_ms` + `retry.jitter_ms`，对可重试错误进行指数退避。
- 限流：`rate_limit.actions_per_sec` 控制全局动作吞吐，超限排队或丢弃（按策略）。
- 熔断：`circuit_breaker.failure_rate_threshold`（如 50%）在 `window_sec` 窗口内触发断路，`half_open_after_sec` 进入半开试探。
- 预算：可选 `max_cost_tokens` 或 `max_actions_per_plan` 作为硬门，以防过度执行。

示例配置（YAML）：

```yaml
execution:
  max_parallel_per_layer: 4
  action_timeout_ms: 30000
  retry:
    max_attempts: 2
    backoff_ms: 200
    jitter_ms: 80
  rate_limit:
    actions_per_sec: 10
  circuit_breaker:
    failure_rate_threshold: 0.5
    window_sec: 60
    half_open_after_sec: 30
  budget:
    max_actions_per_plan: 20
```

伪代码（熔断判定）：

```pseudo
if failures_in_window / total_in_window >= failure_rate_threshold:
  open_circuit()
elif now - last_open_time >= half_open_after_sec:
  half_open()
else:
  closed()
```
