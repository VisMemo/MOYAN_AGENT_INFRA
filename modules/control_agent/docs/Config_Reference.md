# Config Reference — 统一配置模板与示例

本节给出 Control Agent 的集中配置参考与示例（YAML）。建议在应用层按需裁剪、覆盖默认值。

## 1. 配置结构总览

```yaml
router:
  backend: heuristic        # heuristic 或 llm
  min_confidence: 0.5
  timeout_ms: 1200
  fallback: heuristic

session:
  ttl_seconds: 600
  reset_on_domain_switch: true
  risk_reset: true

tail:
  token_budget_ratio: 0.30  # Tail 占总上下文的比例
  # 按模式覆盖
  simple_tail_history_n: 2
  tool_tail_history_n: 4
  complex_tail_history_n: 8

retrieval:
  topk: 8
  card_token_budget: 500

llm_profiles:
  simple:
    model: gpt-4o-mini
    temperature: 0.2
    max_output_tokens: 512
    response_format: json
    tool_choice: none
  tool:
    model: gpt-4o
    temperature: 0.2
    max_output_tokens: 1024
    response_format: json
    tool_choice: auto
  complex:
    model: gpt-4.1
    temperature: 0.1
    max_output_tokens: 2048
    response_format: json
    tool_choice: auto
    reasoning: true

mode_policy_overrides:
  # 可选：按模式覆盖阶段开关与工具清单
  simple:
    enable_retrieval: false
    enable_plan: false
    enable_risk: false
    require_confirmation: false
    enable_execute: false
    enable_concurrency: false
    tools: []
  tool:
    enable_retrieval: true
    enable_plan: true
    enable_risk: true
    require_confirmation: true
    enable_execute: true
    enable_concurrency: false
    tools: [DevicePort, MemoryPort]
  complex:
    enable_retrieval: true
    enable_plan: true
    enable_risk: true
    require_confirmation: true
    enable_execute: true
    enable_concurrency: true
    tools: [DevicePort, MemoryPort]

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
    failure_rate_threshold: 0.5   # 50%
    window_sec: 60
    half_open_after_sec: 30

observability:
  logs: true
  metrics: true
  tracing: true
```

## 2. 字段说明

- router.*：路由后端与回退逻辑的控制（LLM 仅作门卫，不做副作用）。
- session.*：会话 TTL、域切换与高风险重置策略。
- tail.*：按模式的滑窗摘要轮数与预算比例。
- retrieval.*：检索条目与单卡片预算。
- llm_profiles.*：不同模式的模型与参数策略。
- mode_policy_overrides.*：可选，覆盖默认 ModePolicy 阶段开关与工具可用。
- execution.*：执行器并发、超时、重试、限流与熔断策略。
- observability.*：日志、指标与追踪开关。

## 3. 典型配置片段

仅启用启发式路由、短会话、严格确认的工具模式：

```yaml
router:
  backend: heuristic

session:
  ttl_seconds: 600

mode_policy_overrides:
  tool:
    require_confirmation: true
    enable_concurrency: false

execution:
  max_parallel_per_layer: 2
  action_timeout_ms: 15000
```

