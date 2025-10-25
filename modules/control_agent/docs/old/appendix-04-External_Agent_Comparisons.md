# 附录 04：对标调研：OpenAI Codex 与 ByteDance UI-TARS Desktop
> Archived (moved from docs/ on 2025-10-03)
> 对齐：1-Unified_Architecture.md

> **目标**：提炼业界成熟 Agent 系统在上下文工程、数据流、并行与安全治理、Tool/SubAgent 管理等方面的实践，为 `MOYAN_Agent_Infra/docs/视觉长期记忆AI中枢需求分析及架构设计.md` 所描绘的 Control Agent 提供可落地的增强手段。

---

## 1. OpenAI Codex（codex-rs）

### 1.1 架构与数据流
- **事件驱动核心**：`Codex` 结构体作为入口，`Submission`（Op 队列）输入、`EventMsg` 输出；`Tokio` 异步 runtime + `async_channel` 保证非阻塞。
- **会话管理**：`Session` + `TurnContext` 持有 `ConversationHistory`、Tool 配置、审批/沙箱策略；`AgentTask` 以 `tokio::spawn` 并发执行单次回合。
- **模型调用链**：`run_task → run_turn → ModelClient.stream()`，统一封装 Responses API / Chat Completions；流式响应实时映射为事件（`AgentMessageDelta`, `ExecBegin`, `TaskComplete`）。

```mermaid
flowchart LR
    subgraph Frontend
        SUB[Submission Queue]
        EVT[Event Channel]
    end
    SUB -->|Op::UserInput| CODex[Codex::submission_loop]
    CODex -->|spawn| TASK[AgentTask]
    TASK -->|uses| TURN[TurnContext]
    TURN -->|stream| MODEL[ModelClient]
    MODEL -->|ResponseStream| TASK
    TASK -->|emit EventMsg| EVT
    CODex -->|spawn| MCP[McpConnectionManager]
    MCP -->|list tools| TURN
    style CODex fill:#4CAF50
    style TASK fill:#FF9800
    style MODEL fill:#2196F3
```

### 1.2 上下文工程
- **Prompt 组装**：`Prompt` 结构包含历史对话、工具列表、系统指示；模型配置可覆盖 `base_instructions`。
- **上下文预算**：`model_context_window` / `model_max_output_tokens` / `auto_compact_token_limit`，配合 `TokenUsage` 统计实现动态压缩；支持 `build_compacted_history` 对长消息截断并标记。
- **多线程历史**：`review_thread_history` 等隔离“代码审查”上下文，避免污染主线程。

```mermaid
flowchart TD
    H[ConversationHistory] -->|select| PROMPT[Prompt Builder]
    PROMPT -->|system/base_instructions| SYS
    PROMPT -->|tools_config| TOOLS
    PROMPT -->|history window| HIST
    PROMPT -->|user input| USER
    PROMPT --> COMPACT[Auto Compact]
    COMPACT -->|token budget| MODEL
    H --> REVIEW[Review Thread History]
    REVIEW -->|isolated prompt| COMPACT
    style COMPACT fill:#FF9800
    style MODEL fill:#2196F3
```

### 1.3 Tool & SubAgent
- **内建工具**：`plan(update_plan)`, `apply_patch`, `exec(shell|unified_exec)`, `web_search`, `view_image` 等；是否启用由 `ToolsConfig` 控制。
- **MCP 扩展**：公开 `codex`、`codex-reply` 工具供外部启动/续写会话；内部 `McpConnectionManager` 并行列举多源工具。
- **调用治理**：Tool 调用经 `handle_container_exec_with_params` 检查审批策略、沙箱策略；`apply_patch` 先安全评估再委派 `exec`。

```mermaid
flowchart LR
    subgraph ToolsConfig
        PLAN[plan]
        PATCH[apply_patch]
        EXEC[exec]
        SEARCH[web_search]
    end
    MCPConn[McpConnectionManager] -->|list| ToolsConfig
    MODEL -->|tool call| DISPATCH{handle_container_exec_with_params}
    DISPATCH -->|safe?| PATCH
    DISPATCH -->|command| EXEC
    DISPATCH -->|plan update| PLAN
    DISPATCH -->|external| MCPTools[External MCP Tools]
    style DISPATCH fill:#FF9800
```

### 1.4 并发、延迟与政策
- **并发执行**：每个 `AgentTask` 独立 `tokio::spawn` + `AbortHandle` 支持取消；MCP 工具列举并发；事件流消费与 UI 渲染解耦。
- **重试与容错**：`request_max_retries`、`stream_max_retries`、`stream_idle_timeout_ms`；模型流断线自动重连。
- **审批/沙箱**：`AskForApproval`（untrusted/on-failure/on-request/never）与 `SandboxPolicy`（read-only/workspace-write/danger-full-access）组合；macOS seatbelt / Linux prctl 控制子进程生命周期。

```mermaid
graph TD
    SUB --> CODex
    CODex -->|spawn| TASK1[AgentTask #1]
    CODex -->|spawn| TASK2[AgentTask #2]
    TASK1 --> MODEL
    TASK2 --> MODEL
    MODEL -->|retry/backoff| MODEL
    TASK1 -.->|AbortHandle| CODex
    POLICY[Approval & Sandbox Policy] --> TASK1
    POLICY --> TASK2
    style TASK1 fill:#FFCC80
    style TASK2 fill:#FFCC80
    style POLICY fill:#B39DDB
```

### 1.5 对 MOYAN 的启发
1. **事件协议**：采用 Submission/Event 队列进行控制层与 UI 的完全异步解耦，匹配我们对 SSE+TaskClient 的需求。
2. **上下文压缩策略**：引入 `auto_compact_token_limit` 与段落标记机制，结合 MOYAN 的三键检索 + 长记忆，实现自适应窗口管理。
3. **工具治理模板**：`apply_patch` 先静态安全评估、再按审批策略执行的流程可复用到我们即将落地的 TaskClient 网关。
4. **审批模式矩阵**：四档策略可直接映射到 Control Agent 的 Sandbox/Approval 配置接口。

### 1.6 缓存与成本控制
- **Prompt Cache Key**：`ModelClient` 请求中携带 `prompt_cache_key`，由模型提供方去重相同 Prompt，触发 `cached_input_tokens` 计数，减少重复 token 费用。
- **Auto Compact**：触发 `model_auto_compact_token_limit` 时生成压缩摘要，替换长历史，保证上下文不超窗同时降低付费 token。
- **历史缓存指标**：`TokenUsageInfo.cached_input_tokens` 追踪命中量；`EventMsg::TokenCount` 对外暴露，辅助监控成本。
- **工具列表缓存**：MCP 工具清单可懒加载并缓存，避免每次会话启动时对所有服务器冷启动。

```mermaid
flowchart LR
    History[ConversationHistory] -->|auto_compact| Summary
    Summary --> Prompt
    Prompt -->|prompt_cache_key| ModelAPI
    ModelAPI -->|cached_input_tokens| TokenUsage
    TokenUsage --> Metrics[EventMsg::TokenCount]
    MCPTools[MCP Tool List] --> Cache
    Cache --> TurnContext
    style Summary fill:#FFCC80
    style Prompt fill:#4CAF50
    style ModelAPI fill:#2196F3
```

---

## 2. ByteDance UI-TARS Desktop

### 2.1 架构概览
- **Electron + Tarko**：前端（Renderer）与主进程之间通过 `@ui-tars/electron-ipc`（TypeScript + Zod schema）通信；主进程加载基于 Tarko Framework 的 Agent Kernel。
- **Agent Kernel**：`AgentRunner` 协调 `LLMProcessor`、`ToolProcessor`、`LoopExecutor`、`EventStream`；支持 `gui`/`game`/`omni` 等 AgentMode。
- **MCP 后端**：`MCPClient` 管理 `browser/filesystem/command/search` 等服务器，统一工具注册。

```mermaid
graph LR
    subgraph Renderer
        UI[UI Layer]
    end
    subgraph MainProcess
        IPC[@ui-tars/electron-ipc]
        Kernel[Agent Kernel]
        Runner[AgentRunner]
        Event[EventStream]
    end
    subgraph MCP
        Browser
        Filesystem
        Commands
        Search
    end
    UI --> IPC --> Kernel
    Kernel --> Runner
    Runner --> Event --> UI
    Kernel -->|ToolCall| MCPClient
    MCPClient --> Browser
    MCPClient --> Filesystem
    MCPClient --> Commands
    MCPClient --> Search
    style Kernel fill:#4CAF50
    style MCPClient fill:#2196F3
```

### 2.2 上下文工程与记忆
- **多层记忆**：L0（永久）/L1（run）/L2（loop）/L3（ephemeral），结合滑动窗口压缩多模态内容。
- **动态窗口**：针对截图、文本等模态分别应用滑窗策略，缓解长时 GUI 会话的上下文爆炸。
- **系统 Prompt**：`DEFAULT_SYSTEM_PROMPT` 细化语言策略、模态识别（区分浏览器截图 vs 用户图片）、能力边界（Linux Sandbox、浏览器、Shell 等）。

```mermaid
flowchart TD
    L0[永久记忆 L0]
    L1[运行记忆 L1]
    L2[循环记忆 L2]
    L3[瞬时记忆 L3]
    L0 -->|seed prompt| PROMPT
    L1 -->|plan/summary| PROMPT
    L2 -->|tool calls/screenshots| WINDOW
    L3 -->|stream chunks| WINDOW
    WINDOW -->|modal sliding| PROMPT
    PROMPT --> MODEL
    style WINDOW fill:#FFCC80
    style PROMPT fill:#4CAF50
```

### 2.3 事件流与数据流
- **Agent Loop**：分析事件→选工具→等待执行→写回事件→迭代；每次只执行一个工具调用，保证可观察性。
- **EventStream**：`agent_run_start/end`, `tool_call/result`, `assistant_streaming_message` 等统一推送给 UI；支持 `enableStreamingToolCallEvents`。
- **工具链路**：LLM 流式输出 → `GUIAgentToolCallEngine`（T5 prompt 解析）→ `GUIAgentT5Adapter` 转换为 `browser_vision_control` → `GuiAgentPlugin` → `OperatorManager` → 具体 Operator 执行 → 发回 screenshot/结果事件。

```mermaid
sequenceDiagram
    participant Runner as AgentRunner
    participant LLM as LLMProcessor
    participant TCE as GUIAgentToolCallEngine
    participant Adapter as GUIAgentT5Adapter
    participant Plugin as GuiAgentPlugin
    participant Operator as OperatorManager/Operator
    participant Stream as EventStream

    Runner->>LLM: request()
    LLM-->>TCE: streaming chunks
    TCE->>Adapter: finalizeStream()
    Adapter-->>Plugin: browser_vision_control
    Plugin->>Operator: execute(action)
    Operator-->>Plugin: result + screenshot
    Plugin->>Stream: tool_result event
    TCE->>Stream: assistant_streaming_message
    Stream-->>Runner: observations
```

### 2.4 工具、Operator、插件
- **OperatorManager**：按模式选择 `AIOHybrid`（远程桌面+浏览器）、`AIOGame`（游戏扩展）、`NutJS`（本地 OS 控制）、`BrowserOperator`（Puppeteer Web 自动化）。
- **GuiAgentPlugin**：在 `COMPUTER_USE_ENVIRONMENT` 注入 `browser_vision_control` 工具，负责执行后截图回传。
- **Composable ToolCallEngine（omni 模式）**：`GuiToolCallEngineProvider` + `McpToolCallEngineProvider` + `CodeToolCallEngineProvider` 组合以适配 GUI + MCP + 编码场景。

```mermaid
graph TD
    subgraph ToolCallEngineProviders
        GUIProv[GuiToolCallEngineProvider]
        MCPProv[McpToolCallEngineProvider]
        CodeProv[CodeToolCallEngineProvider]
    end
    GUIProv --> Engine[Composable ToolCallEngine]
    MCPProv --> Engine
    CodeProv --> Engine
    Engine --> Plugin[GuiAgentPlugin]
    Plugin -->|mode=gui/omni| OperatorMgr[OperatorManager]
    OperatorMgr -->|gui/omni| AIOHybrid
    OperatorMgr -->|game| AIOGame
    OperatorMgr -->|local| NutJS
    OperatorMgr -->|web| BrowserOperator
    Plugin --> EventStream
    style Engine fill:#FF9800
    style OperatorMgr fill:#4CAF50
```

### 2.5 并发与性能
- **流式调度**：Event Stream 实时推送、`ThrottledHtmlRenderer` UI 防抖、工具执行单线程但结合批量传输。
- **批量/节流**：`AgioBatchProcessor` 将事件批量发送（默认 20 条 / 5s），减少 HTTP 请求；浏览器导航、截图均有性能优化。
- **可配置迭代预算**：`AgentLoopOptions.maxIterations`（默认 1000）限制长任务；`enableStreamingToolCallEvents` 为调试提供细粒度反馈。

```mermaid
flowchart LR
    EventStream --> Throttle[ThrottledHtmlRenderer]
    EventStream --> Batch[AgioBatchProcessor]
    Batch -->|maxBatchSize=20| HTTP[HTTP Sink]
    Runner -->|maxIterations| LoopCtrl[AgentLoopOptions]
    LoopCtrl --> Runner
    EventStream --> Debug[Streaming Tool Call Events]
    style Batch fill:#FFCC80
    style Throttle fill:#B2DFDB
    style LoopCtrl fill:#CE93D8
```

### 2.6 对 MOYAN 的启发
1. **多模态 Sliding Window**：可借鉴 L0-L3 分层和模态差异化压缩策略，融入我们的记忆管道（Qdrant+Neo4j）以支持视觉长记忆。
2. **Operator 抽象**：将硬件/桌面/浏览器控制封装为 Operator，配合 `OperatorManager` 动态选择，与我们计划在 CAL Gateway 上挂载多类设备工具的思路一致。
3. **事件驱动 UI**：EventStream + Screenshot 回传流程适合复制到 Control Agent 的可视化监控面板中，提升 WOW 体验。
4. **Composable Tool Engine**：面向 `omni` 场景的组合式 ToolCallEngine 能够启发我们在 Control Agent 中实现按任务类型动态拼装 Memory/Device/Analysis 工具集。

### 2.7 缓存与成本控制
- **API Memoization**：对 `api/v1/models` 等高频配置接口做 memoize 回调，避免重复请求；配合缓存层决策模型列表。
- **多层记忆压缩**：L0-L3 记忆 + 模态滑窗，在发送给 LLM 前筛选/摘要，降低上下文 token；支持未来 Responses API + 图像缓存以减少多模态成本。
- **事件批处理**：`AgioBatchProcessor` 聚合 AGIO 事件批量发送，降低服务端吞吐压力与网络费用。
- **快照重放**：`AgentSnapshot` 在回放时复用存档工具结果，减少调试阶段的额外 API/工具调用成本。

```mermaid
flowchart LR
    ConfigAPI[api/v1/models] --> Memo[Memoized Callback]
    Memo --> Cache
    Cache --> AgentKernel
    MemoryLayers[L0-L3 Memory] --> Filter[Modal Window Filter]
    Filter --> Prompt
    Prompt --> ResponsesAPI
    Snapshot[AgentSnapshot] --> Replay[Replay Tool Results]
    Events --> Batch
    Batch -->|post| Backend
    style Memo fill:#FF9800
    style Batch fill:#B2DFDB
    style Snapshot fill:#CE93D8
```

---

## 3. 面向 MOYAN Control Agent 的落地建议

### 3.1 架构层
- 采用 **Submission/Event 双向队列 + SSE** 的非阻塞编排，与我们 P0 的 TaskClient 隔离方案对接；引入事件类型与字段对齐 06a 附录（含 `traceId/stepId`）。
- 将 Control Agent Router→状态机→TaskClient→Worker 的链路抽象为与 Codex 相似的 `run_turn` 流程，保证每步可监控、可回放。

```mermaid
sequenceDiagram
    participant UI as UI/SSE
    participant Router as Control Router
    participant State as State Machine
    participant Task as TaskClient
    participant Worker as Worker Pool

    UI->>Router: Submission (Op)
    Router->>State: classify(request)
    State->>Task: submit(TaskRequest)
    Task->>Worker: dispatch(job)
    Worker-->>Task: TaskResult
    Task-->>State: result/metrics
    State-->>Router: step outcome
    Router-->>UI: Event (traceId, stepId)
```

### 3.2 上下文与记忆
- 引入 **auto compact**、多层记忆（L0-L3）映射到我们的 `session/run/episode` 层级，配合三键（`user_id/memory_domain/run_id`）治理，实现视觉/文本混合窗口管理。
- 在 MemoryPort 中实现 **模态化滑窗策略**（图像走摘要/特征、文本走滑动窗口），借鉴 UI-TARS 的分层压缩。

```mermaid
flowchart TD
    subgraph MemoryPort
        L0[L0 永久]
        L1[L1 会话]
        L2[L2 回合]
        L3[L3 瞬时]
    end
    Inputs -->|三键过滤| L0
    Inputs --> L1
    Inputs --> L2
    Sensor[视觉/传感器] --> Feature[特征提取]
    Feature --> L2
    L0 & L1 & L2 & L3 --> Mixer[Modal Sliding Window]
    Mixer --> Compact[Auto Compact]
    Compact --> Prompt
    Prompt --> Model
    style Mixer fill:#FFCC80
    style Compact fill:#FF9800
```

### 3.3 工具体系
- 构建 **Tool Registry + OperatorManager**：面向设备控制、代码执行、数据分析、GUI/Sandbox 等设定统一接口，支持组合式 ToolCallEngine。
- 吸收 Codex 的审批/沙箱策略，结合我们现有 `approval_policy`，在 TaskClient 层面统一治理（白名单、频控、审计、权限升级流程）。

```mermaid
graph TD
    Registry[Tool Registry] --> Router
    Router --> OperatorMgr
    Router --> Sandbox[Sandbox & Approval]
    OperatorMgr --> DeviceTool[Device Operator]
    OperatorMgr --> DataTool[Data Analysis]
    OperatorMgr --> CodeTool[Code Interpreter]
    OperatorMgr --> GuiTool[GUI Operator]
    Sandbox --> TaskClient
    TaskClient --> Worker
    Worker --> Audit[Audit & Metrics]
    style Router fill:#4CAF50
    style Sandbox fill:#B39DDB
```

### 3.4 并发与性能
- 借鉴 Codex 的 **并发任务 + AbortHandle** 机制，为 Control Agent 的复杂任务提供中断能力。
- 继承 UI-TARS 的 **事件批量与节流策略**，在 SSE 发送模块中实现 `batch_size/flush_interval` 与 UI 防抖，保证可视化流畅度。

```mermaid
flowchart LR
    Submission --> Dispatcher
    Dispatcher -->|spawn| TaskA[Task A]
    Dispatcher -->|spawn| TaskB[Task B]
    Dispatcher -->|spawn| TaskC[Task C]
    TaskA -.-> Abort
    TaskB -.-> Abort
    TaskC -.-> Abort
    EventBus --> Batch
    EventBus --> Throttle
    Batch --> SSE
    Throttle --> SSE
    SSE --> UI
    style Dispatcher fill:#4CAF50
    style Batch fill:#FFCC80
    style Throttle fill:#B2DFDB
```

### 3.5 WOW 体验场景
- **可视化化执行轨迹**：结合 EventStream Screenshot（UI-TARS）+ 执行计划（Codex plan tool），在前端展示“计划→执行→结果”的全过程。
- **多模态主动提案**：利用 Operator 层收集截图/传感器数据，透过 MemoryPort 触发 Observer Agent 提案，实现“它居然知道并执行了这个”的惊喜感。
- **跨流程自适应上下文**：通过 auto-compact + L0-L3 记忆，让 Control Agent 在长任务中保持上下文稳定，展示长程推理与协作能力。

```mermaid
sequenceDiagram
    participant User
    participant Control as Control Agent
    participant Memory as MemoryPort
    participant Observer as Observer Agent
    participant Device as Operator/Device Layer
    participant UI as Visualization

    User->>Control: high-level request
    Control->>Memory: retrieve context (L0-L3)
    Control->>Device: execute planned steps
    Device-->>Control: results + telemetry
    Control->>Memory: write new facts/preferences
    Memory->>Observer: trigger proposals
    Observer-->>Control: proactive suggestion
    Control-->>UI: timeline + screenshots + plan status
    UI-->>User: WOW experience
```

### 3.6 成本控制与缓存策略
- **Prompt Cache Key 映射**：在 TaskClient 返回结果前维护 `prompt_cache_key`，并将 `cached_input_tokens` 等指标暴露到观测层，形成成本仪表板。
- **记忆压缩落地**：结合 L0-L3 + auto compact，在 MemoryPort 写入时直接生成摘要缓存，默认查询优先命中摘要以减少长文本注入。
- **工具与 API Memo**：对 CAL/MCP 工具描述、模型列表、配置接口加 memoize 层；工具调用结果可选写入短期缓存（按 `run_id` 和参数哈希），避免重复高成本操作。
- **事件批处理标准化**：SSE 管道接入批量发送与 UI 防抖策略，减少网络交互成本。

```mermaid
flowchart TD
    PromptBuilder --> CacheKey[prompt_cache_key]
    CacheKey --> ModelAPI
    ModelAPI --> TokenMetrics[cached_input_tokens]
    TokenMetrics --> Observability
    MemoryPort --> SummaryCache
    SummaryCache --> PromptBuilder
    ToolConfig --> MemoLayer
    MemoLayer --> TaskClient
    TaskClient --> ResultCache[run_id scoped cache]
    ResultCache --> TaskClient
    SSEEvents --> BatchSend
    BatchSend --> UI
    style SummaryCache fill:#FFCC80
    style MemoLayer fill:#B39DDB
    style BatchSend fill:#B2DFDB
```

---

## 4. 下一步行动清单
1. **任务队列接入**：基于 Codex 的并发模型完成 TaskClient（Celery/NATS）生产实现，并在 ToolExecutor 中接管所有重算。
2. **上下文压缩增强**：实现 auto compact + 模态滑窗，结合记忆管线（Qdrant+Neo4j）落地三层记忆策略。
3. **工具治理统一化**：对标 Codex `apply_patch` 流程，完成审批矩阵、沙箱策略、Tool JSON Schema、事件审计。
4. **事件可视化**：构建 EventStream Dashboard（计划中 SSE → UI），引入 UI-TARS 的 screenshot 回传与批量策略。
5. **WOW 场景脚本**：挑选 2-3 个“复杂计划 + 多模态输入 + 多工具协作”的演示脚本，验证上述能力组合。

---

> 本文信息来源：
> - openai/codex（DeepWiki 调研）
> - bytedance/UI-TARS-desktop（DeepWiki 调研）
> - MOYAN_Agent_Infra/docs/视觉长期记忆AI中枢需求分析及架构设计.md
