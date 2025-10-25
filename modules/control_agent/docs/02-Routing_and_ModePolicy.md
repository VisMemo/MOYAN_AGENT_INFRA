# 02. Routing and Mode Policy — 路由三轨与模式策略

## 2.1 Router：轻量门卫 + 兜底回退

- 输入：`intent_text`
- 输出：`route in {simple, tool, complex}`, `confidence`, `mode_hint in {short, task}`
- 后端：
  - 启发式关键字分类（默认）
  - LLM 分类（可选，低置信或异常回退启发式）

```mermaid
sequenceDiagram
  participant USER as User
  participant R as Router
  participant H as Heuristic
  participant L as LLM
  USER->>R: intent_text
  alt llm enabled
    R->>L: classify
    L-->>R: route, confidence
    R->>H: fallback if low conf
    H-->>R: route_fallback
  else
    R->>H: classify
    H-->>R: route
  end
  R-->>USER: route, mode_hint
```

## 2.2 ModePolicy（代码级“硬”策略）

ModePolicy 控制编排核各阶段开关与参数，示例：

- 阶段开关：`enable_retrieval`, `enable_plan`, `enable_risk`, `require_confirmation`, `enable_execute`, `enable_concurrency`
- 工具策略：`tools` 允许列表、`tool_choice in {none, auto}`
- Tail 策略：`tail_history_n`, `tail_token_budget_ratio`, `retrieval_topk`

### 路由分类（LLM+Schema + 启发式回退）

- 默认使用 LLM 进行分类，并提供轻量 JSON Schema 作为 `response_format`：
  - 结构：`{"route": "simple|tool|complex", "confidence": 0..1}`（strict:true）
  - 解析优先使用 `resp.parsed`，失败则回退解析文本；
  - 若分类失败或 `confidence < min_confidence`，回退至启发式 `_classify_heuristic`。
- `min_confidence` 默认 0.5，可在 `Router(min_confidence=x)` 配置。
- 会话治理：`ttl_seconds`, `reset_on_domain_switch`, `risk_reset`

```mermaid
flowchart LR
  A[route] --> B[ModePolicy]
  B --> C[Mode simple]
  B --> D[Mode tool]
  B --> E[Mode complex]
```

## 2.3 运行期升级/降级（按事实而非猜想）

- 升级为 complex（任一）：计划多步/存在依赖/多次确认/回滚；尾部预算连续吃满；用户显式“继续/下一步”；跨设备/跨域协同。
- 保持/降级为 short（任一）：单步完成；确认后直接执行；完成/失败；域切换或高风险触发重置。

## 2.4 配置建议（示例）

```toml
[router]
backend = "heuristic"   # or "llm"
min_confidence = 0.5
timeout_ms = 1200
fallback = "heuristic"

[session]
ttl_seconds = 600
reset_on_domain_switch = true
risk_reset = true

[tail]
max_turns = 6
token_budget_ratio = 0.3

[retrieval]
topk = 8
card_token_budget = 500
```

## 2.5 配置参考表（Router 与 ModePolicy）

| Key | Type | Default | 说明 |
| --- | --- | --- | --- |
| router.backend | string | heuristic | 路由后端，支持 heuristic 或 llm |
| router.min_confidence | number | 0.5 | LLM 路由的最小置信度，低于则回退启发式 |
| router.timeout_ms | int | 1200 | LLM 分类超时，超时即回退启发式 |
| router.fallback | string | heuristic | 回退策略，仅支持 heuristic |
| session.ttl_seconds | int | 600 | 会话空闲过期时间 |
| session.reset_on_domain_switch | bool | true | 域切换时强制新会话 |
| session.risk_reset | bool | true | 高风险动作前强制新会话 |
| tail.max_turns | int | 6 | Tail 最大摘要轮数上限（实际由模式覆盖） |
| tail.token_budget_ratio | number | 0.3 | Tail 预算占总上下文比例 |
| retrieval.topk | int | 8 | 检索条目上限 |
| retrieval.card_token_budget | int | 500 | 单卡片预算上限 |

ModePolicy 装配示例（按 route 切换）：

```pseudo
function build_mode_policy(route):
  if route=='simple':
    return {
      enable_retrieval: false,
      enable_plan: false,
      enable_risk: false,
      require_confirmation: false,
      enable_execute: false,
      enable_concurrency: false,
      tools: [],
      tool_choice: 'none',
      tail_history_n: 2
    }
  if route=='tool':
    return {
      enable_retrieval: true,
      enable_plan: true,
      enable_risk: true,
      require_confirmation: true,
      enable_execute: true,
      enable_concurrency: false,
      tools: ['DevicePort','MemoryPort'],
      tool_choice: 'auto',
      tail_history_n: 4
    }
  # complex
  return {
    enable_retrieval: true,
    enable_plan: true,
    enable_risk: true,
    require_confirmation: true,
    enable_execute: true,
    enable_concurrency: true,
    tools: ['DevicePort','MemoryPort'],
    tool_choice: 'auto',
    tail_history_n: 8
  }
```

伪代码示例

```pseudo
route, conf = router.classify(intent)
mode_hint = (route == 'complex' ? 'task' : 'short')

policy = {
  enable_retrieval: (route != 'simple'),
  enable_plan:      (route != 'simple'),
  enable_risk:      (route != 'simple'),
  require_confirmation: (route == 'tool' || route == 'complex'),
  enable_execute:   (route != 'simple'),
  enable_concurrency: (route == 'complex'),
  tools: (route == 'simple' ? [] : ['DevicePort','MemoryPort']),
  tool_choice: (route == 'simple' ? 'none' : 'auto'),
  tail_history_n: (route == 'simple' ? 2 : route == 'tool' ? 4 : 8)
}
```
