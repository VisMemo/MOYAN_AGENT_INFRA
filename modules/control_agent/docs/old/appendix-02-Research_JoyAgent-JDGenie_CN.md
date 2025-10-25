# 附录 02：JoyAgent-JDGenie 后端 Agent 深度调研（与 MOYAN Control Agent 对齐）
> Archived (moved from docs/ on 2025-10-03)

版本：v0.1（首轮骨架）
更新人：Agent 调研助手（Deep Wiki MCP 驱动）
更新时间：2025-09-30

—— 本文基于对开源库 jd-opensource/joyagent-jdgenie 的后端 Agent 代码与文档的深度阅读（通过 Deep Wiki MCP），对其架构/编排/工具/数据契约/可靠性进行调研与拆解，并在 MOYAN 的“视觉长期记忆 AI 中枢”战略目标与 Control Agent 交互中枢定位下，提出可借鉴与落地建议。本文将持续追加与更新（版本记录见文末）。

## 交付物概要（放在最前，便于快速评审）

本节按交付物结构，系统性梳理 JoyAgent 的架构/模块/功能/数据流，并给出 MOYAN Control Agent 的对齐设计与“借鉴理由”。详细论证见后续章节。

- 项目概览：架构、目录树、核心组件职责
  - 架构（后端 Agent 范畴）：
    - Java `genie-backend:8080`（编排+API/SSE）↔ Python `genie-tool:1601`（工具执行）↔ MCP 客户端 `genie-client:8188`
  - 目录树（关键）：
    - `genie-backend/src/main/java/com/jd/genie/controller/GenieController.java`（SSE/入口，buildToolCollection）
    - `genie-backend/src/main/java/com/jd/genie/agent/agent/*`（Base/Planning/Executor/React/AgentContext）
    - `genie-backend/src/main/java/com/jd/genie/agent/tool/*`（BaseTool/ToolCollection + Tool 适配器）
    - `genie-backend/src/main/resources/application.yml`（LLM/Agent/工具/URL 配置）
    - `genie-tool/genie_tool/tool/*`（code_interpreter/report/nl2sql/table_rag/...）
  - 职责要点：编排双轨（Plan-Execute/React）、工具网关（OkHttp→Python/MCP）、SSE 统一事件流。

- 数据流与状态：任务/计划/执行模型、边界
  - Planner：最多 5 步任务拆解，通过 `PlanningTool` 维护步骤与状态
  - Executor：Reasoning→Tool 调用→Observe/Reflect；40 步上限
  - React：Think-Act-Observe 循环，200 字思考约束
  - 现状：未见 Java 侧 DAG/拓扑调度实现；为“顺序单步 + 线程池提交”的推进模型

- 工具系统：声明协议、治理策略、调用路径
  - Java `BaseTool/ToolCollection` 极简协议 + MCP 注入；配置驱动工具签名/URL
  - 调用链：ExecutorAgent.act → Tool 适配器（OkHttp）→ Python/MCP → SSE 返回
  - 参数：CodeInterpreter/DeepSearch/Report/DataAnalysis 的 DTO 字段已整理（见战术层）
  - 治理短板：缺 JSON Schema 强校验、白名单/频控/冷却、统一熔断与审计

- 可靠性/观测：指标/追踪/熔断/降级实践
  - 现状：以 OkHttp 超时为主；少量一次性重试；无统一 Resilience4j/Micrometer/OTel
  - MOYAN 蓝图：按域配置 timeout/retry/backoff/circuit/bulkhead，统一 metrics/trace/logs，SSE 心跳/背压/重连策略（已给出键位建议）

- 测试/样例：最小跑通路径（忽略前端）
  - 启动顺序：`genie-tool:1601` → `genie-client:8188`（可选）→ `genie-backend:8080`
  - 健康：`1601/health`、`8188`、`8080`；或用 `Genie_start.sh` 一键
  - SSE 接口：`POST /web/api/v1/gpt/queryAgentStreamIncr`（`GptQueryReq{requestId,user,query,deepThink,outputStyle}`）
  - 示例事件序列：`plan_thought → plan → task → tool_result → html/markdown/ppt → result`
  - 样例 data 帧与最小必填配置（application.yml/.env_template）详见“战术层：契约清单”

- 可借鉴与迁移（对齐 MOYAN Control Agent）
  - 借鉴：双轨编排；Java 控制面 + Python 算力面；SSE+文件产物；DataAgent 的 TableRAG/NL2SQL 流水线
  - 补齐：工具治理（Schema/白名单/频控/沙箱/审计）、可靠性与观测（Resilience4j+Micrometer/OTel）、DAG/状态机引擎
  - 记忆中枢：在搜索/报告/NL2SQL 前后挂 MemoryPort 钩子（召回→压缩→提示→写回闭环）

  - 待进一步问题（Deep Wiki 继续回答）
  - 源码片段：SSEPrinter.send/Handler.buildIncrResult/buildToolCollection 的关键行
  - DTO 完整字段：部分请求对象的可选项/默认值与 UI 渲染映射
  - 可靠性与观测：是否存在隐藏配置项/拦截器；性能与基线测试

---

## 图解总览（大量 Mermaid 图表）

### 与 04-Agent_Flow.md 的对比与建议（摘要）

```mermaid
graph LR
  subgraph 04-Agent_Flow
    LG[LangGraph Orchestrator]
    RN[Retriever/Context/Reasoner]
    TG[ToolExecutor]
    OR[Orchestrator/Delegator]
    AG[Aggregator]
  end
  subgraph JoyAgent
    JB[Java Backend Orchestrator]
    AGT[Planner/Executor/React]
    TCOLL[ToolCollection]
    PYT[Python Tools]
    SSE[SSE Streaming]
  end
  LG --> RN --> TG --> OR --> AG
  JB --> AGT --> TCOLL --> PYT --> SSE
```

- 编排栈：
  - 04 采用 LangGraph（Python）节点化编排；Joy 为 Java 服务式编排（未见 DAG 引擎）。
  - 建议：MOYAN 保持 Python/LangGraph（与 Memory/多模管线耦合更低），借鉴 Joy 的 ToolRegistry/SSE/事件契约与 Python 工具实现。
- 模式路由：
  - 04 显式“模式选择/任务分类”；Joy 以配置与字段（如 deepThink）决定 AgentType。
  - 建议：实现 Router 节点（复杂度/风险/输出风格），并映射到 ReAct/Plan-Execute/多Agent委托。
- 子Agent 角色：
  - 04：Planner/Risk/Device/Memory/Scene；Joy：Planner/Executor/React/DataAgent。
  - 建议：保留 04 的角色谱系；将 Joy 的 DataAgent 视为“数据分析专家链”（TableRAG/NL2SQL/诊断），Device 通过 CAL 作为 Tool 接入；新增 RiskAgent 与 ConfirmationGate。
- DAG/并发：
  - 04 中 Planner 产出 DAG；Joy 未实现 DAG 引擎。
  - 建议：引入 DAG/状态机引擎，节点绑定 Tool/IO；对齐 04 的并行/聚合策略。
- 记忆与上下文：
  - 04 有 Memory→Prompt 的规范流程；Joy 有 TableRAG/NL2SQL 但缺统一记忆底座。
  - 建议：接入 MemoryPort（Qdrant+Neo4j），记忆读/写与提示工程贯通；在搜索/报告/NL2SQL 前后挂 Memory 钩子。
- Token 预算：
  - 04 有预算与滑窗策略；Joy 主要配置化 prompt。
  - 建议：落地预算分配与滑窗/摘要策略，并作为 PromptBuilder 的强约束。
- 确认闸门：
  - 04 有 ConfirmationGate；Joy 未见。
  - 建议：对高风险设备控制/付费/写操作增设确认环节。
- 工具治理：
  - 04 抽象工具；Joy 有 ToolCollection/MCP，但参数校验/白名单/冷却/沙箱薄弱。
  - 建议：强制 JSON Schema 校验、频控/冷却、资源/文件沙箱与审计，统一熔断与退避。
- 观测与可靠性：
  - 04 未细化；Joy 以超时为主。
  - 建议：统一 Resilience4j + Micrometer/OTel（指标/trace/log），SSE 健康策略。

### A. JoyAgent 系统总览

```mermaid
graph TD
  subgraph Frontend[:3000]
    UI[React UI]
  end
  subgraph Backend[:8080]
    GC[GenieController]
    GPS[GptProcessService]
    MAS[MultiAgentService]
    AH[AgentHandlerConfig]
    SSE[SSEPrinter]
  end
  subgraph Agents[Agents]
    PLAN[PlanningAgent]
    EXEC[ExecutorAgent]
    REACT[ReactImplAgent]
    TC[ToolCollection]
  end
  subgraph ToolsPython[:1601]
    CI[Code Interpreter]
    DS[Deep Search]
    RP[Report]
    DA[Data Analysis]
    NL2SQL[NL2SQL]
    TRAG[TableRAG]
  end
  subgraph MCP[:8188]
    MCPClient[MCP Client]
  end
  UI -->|SSE| GC --> GPS --> MAS --> AH
  MAS -->|dispatch| PLAN
  MAS -->|dispatch| EXEC
  MAS -->|dispatch| REACT
  PLAN --> TC
  EXEC --> TC
  REACT --> TC
  TC -->|OkHttp| CI
  TC -->|OkHttp| DS
  TC -->|OkHttp| RP
  TC -->|OkHttp| DA
  MAS --> SSE --> UI
  TC -->|MCP Tool| MCPClient
```

### B. JoyAgent 后端模块与依赖

```mermaid
graph TB
  GC[GenieController] --> GPS[GptProcessServiceImpl]
  GPS --> MAS[MultiAgentServiceImpl]
  MAS --> HMAP[EnumMap<AgentType,AgentResponseHandler>]
  HMAP --> PHDL[PlanSolveAgentResponseHandler]
  HMAP --> RHDL[ReactAgentResponseHandler]
  MAS -->|build AgentRequest| DTOs[AgentRequest/GptQueryReq]
  GC -->|buildToolCollection| TCOLL[ToolCollection]
  TCOLL --> TOOLS[CodeInterpreterTool/DeepSearchTool/ReportTool/DataAnalysisTool/McpTool]
  TOOLS --> OKHTTP[OkHttpUtil / OkHttpClient]
  MAS --> SPR[SSEPrinter]
```

### C. JoyAgent 端到端流（SSE 序列）

```mermaid
sequenceDiagram
  participant UI as UI
  participant GC as GenieController
  participant GPS as GptProcessService
  participant MAS as MultiAgentService
  participant H as AgentResponseHandler
  participant A as Agent(Plan/Exec/React)
  participant T as ToolAdapter(OkHttp)
  participant PY as Python Tools

  UI->>GC: POST /web/api/v1/gpt/queryAgentStreamIncr
  GC->>GPS: queryMultiAgentIncrStream(req)
  GPS->>MAS: searchForAgentRequest(req, emitter)
  MAS->>H: handle by AgentType
  H->>A: run/step(...)
  A->>T: execute tool(...)
  T->>PY: HTTP JSON (stream)
  PY-->>T: SSE chunk
  T-->>H: ToolResult
  H-->>MAS: EventMessage
  MAS-->>GC: sseEmitter.send(data)
  GC-->>UI: event: plan_thought/plan/task/tool_result/html/...
```

### D. JoyAgent 工具注入（buildToolCollection）

```mermaid
flowchart TD
  Start[buildToolCollection] --> CheckStyle{outputStyle == 'dataAgent'?}
  CheckStyle -- Yes --> AddDA[add ReportTool + DataAnalysisTool]
  CheckStyle -- No --> AddFile[add FileTool]
  AddDA --> ConfTools
  AddFile --> ConfTools
  ConfTools[load from application.yml: tool_list] --> DynAdd[add code/report/deep_search/data_analysis]
  DynAdd --> MCP
  MCP[for each mcp_server: listTool + addMcpTool]
```

### E. JoyAgent DataAgent 子流程（NL2SQL/TableRAG）

```mermaid
sequenceDiagram
  participant MAS as MultiAgentService
  participant DAS as DataAgentService
  participant TR as TableRagService
  participant NL as Nl2SqlService
  participant PY as Python DataAgent
  MAS->>DAS: chatQuery(...)
  DAS->>TR: tableRag(req)
  TR->>PY: POST /v1/tool/table_rag
  PY-->>TR: schema list
  TR-->>DAS: schema (with retry on failure)
  DAS->>NL: runNL2SQLSync|Sse(req)
  NL->>PY: /v1/tool/nl2sql (SSE)
  PY-->>NL: sql / chart / data
  NL-->>DAS: ChatQueryData
  DAS-->>MAS: SSE event (data_analysis)
```

### F. MOYAN Control Agent 架构（对齐 JoyAgent 并扩展）

```mermaid
graph TB
  subgraph Control[Control Agent Core]
    Router[Query Router]
    Plan[Planner]
    Exec[Executor]
    React[React]
    DAG[DAG/State Engine]
    Mem[MemoryPort Qdrant+Neo4j]
    ToolReg[Tool Registry: JSON Schema]
  end
  subgraph Gateways
    SSE[SSE Gateway]
    CAL[CAL Gateway]
    MCP[MCP Client]
  end
  subgraph Observability
    Res[Resilience4j]
    Met[Micrometer Metrics]
    Tr[OTel Trace]
    Log[Structured Logs]
  end
  Router-->Plan
  Router-->Exec
  Router-->React
  Plan-->DAG
  Exec-->DAG
  React-->ToolReg
  DAG-->ToolReg
  ToolReg-->CAL
  ToolReg-->MCP
  Router-->Mem
  Mem-->Router
  SSE-->Router
  Res-->Router
  Met-->Router
  Tr-->Router
  Log-->Router
```

### G. MOYAN Control Agent 数据流（含记忆闭环）

```mermaid
flowchart TD
  User[User Input] --> SSE
  SSE --> Router{Analyze}
  Router -->|Simple| React
  Router -->|Complex| Plan
  Plan --> DAG
  React --> DAG
  DAG --> Tool[Tool Gateway]
  Tool --> MemFetch[Memory.search]
  MemFetch --> Compress[Compress/Rerank]
  Compress --> Prompt[Prompt Compose]
  Prompt --> Tool
  Tool --> Output[Files/Answers]
  Output --> MemWrite[Memory.write]
  Output --> SSE
  MemWrite --> SSE
```

### H. MOYAN DAG/状态机（节点/依赖/并发）

```mermaid
graph LR
  A[Init Plan] --> B1[Search Background]
  A --> B2[Search Data]
  B1 --> C[Aggregate]
  B2 --> C
  C --> D[Code Analysis]
  D --> E[Generate Report]
  style C fill:#eef,stroke:#88f
  style D fill:#eef,stroke:#88f
```

### I. 可靠性/观测通道

```mermaid
graph TD
  subgraph Resilience
    TO[Timeout]-->|retry/backoff| RT[Retry]
    RT --> CI[Circuit]
    CI --> BH[Bulkhead]
  end
  subgraph Telemetry
    MM[Micrometer] --> PR[Prometheus]
    OT[OpenTelemetry] --> TRC[Collector]
    LG[Structured Logs]
  end
  Flow[Controller→Agent→Tool→HTTP] --> TO
  Flow --> MM
  Flow --> OT
  Flow --> LG
```

### J. 安全与沙箱（Code Interpreter）

```mermaid
graph TB
  subgraph Sandbox
    CPU[CPU Limit]
    MEM[Memory Limit]
    TIME[Exec Timeout]
    FS[File Whitelist]
    NET[Network Allowlist]
    AUDIT[Audit Log]
  end
  Ci[Code Interpreter] --> CPU
  Ci --> MEM
  Ci --> TIME
  Ci --> FS
  Ci --> NET
  Ci --> AUDIT
```

## 0. MOYAN Control Agent 的战略-战役-战术（三级目标）

为对齐《MOYAN_Agent_Infra/docs/视觉长期记忆AI中枢需求分析及架构设计.md》的“视觉长期记忆 AI 中枢”战略，并将 Control Agent 打造成“全能交互中枢”，本节按照“用户侧产品需求 → 架构与功能模块规划 → 抽象/代码/入参出参的落地规划”分三层描述：

- 战略（用户侧的产品需求）
  - 目标用户与核心场景：多模输入（文本/语音/视频）的一体化问答、检索、分析、报告、设备控制；
  - 期望产物：HTML/Markdown/PPT/CSV/设备状态变更；
  - 交互路径：SSE 增量反馈（可见进度）+ 文件产物（可落地）；
  - 质量指标：响应时延/完成率/可解释性/可操作性/记忆闭环度（事实/偏好写回命中率）。

- 战役（架构及功能模块规划设计）
  - 编排模式：ReAct（快）+ Plan-Execute（稳）；
  - 工具系统：Tool Registry + JSON Schema 强校验 + 安全/频控/沙箱/审计；
  - 记忆中枢：MemoryPort（Qdrant+Neo4j）接入检索—压缩—提示—写回；
  - 通道与网关：SSE/文件产物通道，CAL Gateway（设备控制）与外部工具（MCP）；
  - 配置中心：Prompt/模型/路由在线热更；
  - 可靠性与可观测：Resilience4j + Micrometer/OTel。

- 战术（抽象层/代码/入参出参的规划落实）
  - 抽象接口：Agent（Planner/Executor/React）、Tool、Memory、Router、CAL；
  - 关键类与方法签名：Controller（SSE 端点）、Service（编排）、ToolAdapter（HTTP 调用）；
  - 契约：SSE 事件 schema、Tool 参数 JSON Schema、错误码与降级矩阵、配置键位；
  - 可靠性策略：超时/重试/退避/熔断/舱壁配置；
  - 安全策略：Code Interpreter 资源/时长/文件列表与大小限制、审计；
  - 验收：用例/时序图/表格化契约清单，可直接联调实现。

## 1. 我们为何借鉴 JoyAgent（架构/技术/代码）

- 与目标高度契合
  - 双轨编排模式（Plan-Execute 与 ReAct）贴合“快交互 + 稳产出”的交互中枢诉求；
  - Java 编排 + Python 工具解耦契合我们“控制面/算力面分离”的工程实践；
  - SSE 增量流 + 文件产物管线，可快速形成面向用户的“看得见进度/拿得到产物”的体验闭环。
- 工程化优势
  - 配置中枢（YAML）统一管理 Prompt/模型/工具签名/服务 URL，易于策略化演进与灰度；
  - 工具协议极简（BaseTool/ToolCollection）+ MCP 扩展，使外部能力纳管简单直接；
  - DataAgent 的 TableRAG/NL2SQL/诊断分析流水线具备可复制的“数据智能问数”形态。
- 风险与差距（我们计划补齐）
  - 可靠性与观测偏薄：缺统一重试/熔断/舱壁与指标/trace；
  - 工具治理不足：缺 JSON Schema 强校验/频控/沙箱/审计；
  - “跨任务记忆/工具进化”更多停留在设计；我们将结合 MemoryPort 与 SOP/Playbook 将其工程化。

> 结论：JoyAgent 的编排/工具/产物与配置化思路与我们目标一致，适合作为“结构与路径”的参考；其可靠性/观测与治理部分需要我们按 MOYAN 的 SRE 与安全标准补齐。

## 2. 摘要（TL;DR）

- JoyAgent-JDGenie 采用“Java 编排 + Python 工具”双语言解耦：Java `genie-backend` 负责多 Agent 编排（Planner/Executor/React）与 API/SSE 网关；Python `genie-tool` 承载 Code Interpreter、Deep Search、Report、NL2SQL/TableRAG 等重算与 I/O 能力；`genie-client` 作为 MCP 客户端对接外部工具。
- 编排模式双轨：Plan-and-Execute（任务拆解→执行）与 ReAct（Think-Act-Observe）均可，通过 `application.yml` 配置 prompt、步数与模型，SSE 增量流式输出统一到前端。
- 工具系统协议极简（Java `BaseTool` + `ToolCollection`），并可注入 MCP 工具；HTTP 调用基于 OkHttp，默认提供连接/读写/调用超时；重试与观测相对薄弱（少量手工重试，无统一熔断/指标/trace）。
- 数据智能问数链（Python）：TableRAG 两阶段召回 + NL2SQL 四阶段流水 + 诊断分析/SOP 规划，具备面向 BI Copilot 的可复用性。
- 对 MOYAN Control Agent 的启示：
  - 采用“计划-执行解耦 + ReAct 兜底”的交互中枢，面向用户的多模式输出（HTML/MD/PPT/表格）与文件产物串联端到端体验；
  - 将工具协议强类型化（JSON Schema/Pydantic），建立白名单/频控/超时熔断/审计；
  - 对齐“视觉长期记忆中枢”：在检索/压缩/报告流水线中注入统一 MemoryPort，形成记忆读/写/重排闭环；
  - 快速补齐可靠性与可观测（Resilience4j + Micrometer/OTel），并模板化 SSE 事件契约与前端渲染。

## 3. 架构映射（与 MOYAN “三横两纵” 对齐）

- 交互层（MOYAN）：Control Agent SSE/UI 网关
  - Joy 对应：`GenieController`（Java）暴露 `/web/api/v1/gpt/queryAgentStreamIncr`，返回 `SseEmitter`。
- 编排层（MOYAN）：计划-执行与 ReAct 并行模式，事件驱动
  - Joy 对应：`PlanningAgent` / `ExecutorAgent` / `ReactImplAgent`（Java），按 YAML 配置的 prompt/model/steps 工作；
  - AgentContext 注入 ToolCollection，实现工具可用性与路由。
- 执行层（MOYAN）：工具/算子/外部系统调用
  - Joy 对应：`genie-tool`（Python）实现 Code Interpreter/Deep Search/Report/NL2SQL/TableRAG；Java 以 OkHttp 作为调用桥。
- 记忆通道（MOYAN）：统一 MemoryPort（Qdrant+Neo4j）
  - Joy 对应：TableRAG/NL2SQL/分析链路中存在向量召回与数据模型，但“跨任务工作流记忆/工具进化”更多是设计概念，尚缺统一可观测/治理的底座；建议在 MOYAN 接入 MemoryPort.core，替换/增强 Joy 的 RAG 接口。
- 控制通道（MOYAN）：CAL Gateway 聚合（设备/协议）
  - Joy 对应：不直接覆盖设备控制，可通过 MCP Tool/自定义 Tool 扩展；MOYAN 可将 CAL 作为“工具”形式注入。

## 4. 核心组件与代码入口（后端 Agent 相关）

- API & 流式：`genie-backend/src/main/java/com/jd/genie/controller/GenieController.java`
  - `@RequestMapping("/web/api/v1/gpt/queryAgentStreamIncr", produces=TEXT_EVENT_STREAM)` → `SseEmitter`，委托 `gptProcessService.queryMultiAgentIncrStream`；
  - `@PostMapping("/AutoAgent")` 亦返回 `SseEmitter`，内含心跳与监听。
  - `GptProcessServiceImpl.queryMultiAgentIncrStream(GptQueryReq req)`：设置 SSE 超时（约 1 小时）、补齐 traceId/user/deepThink 后构建 `SseEmitter` 并调用 `multiAgentService.searchForAgentRequest(req, emitter)`；
  - `MultiAgentServiceImpl.searchForAgentRequest(GptQueryReq, SseEmitter)`：转换为 `AgentRequest` 并交由 `handleMultiAgentRequest`；后者根据 `AgentType` 从 `handlerMap` 选择 `AgentResponseHandler`，期间多次 `sseEmitter.send(...)` 心跳/增量推送。
- Agent 编排：`genie-backend/src/main/java/com/jd/genie/agent/agent/`
  - `BaseAgent`（执行循环）、`PlanningAgent`（拆解）、`ExecutorAgent`（工具执行）、`ReactImplAgent`（ReAct），`AgentContext`（上下文）。
- 工具协议/注册：`genie-backend/src/main/java/com/jd/genie/agent/tool/`
  - `BaseTool`（name/description/toParams/execute）、`ToolCollection`（add/get/execute + MCP）
  - Java 侧工具适配器：`CodeInterpreterTool`/`DeepSearchTool`/`ReportTool`/`DataAnalysisTool`/`McpTool`（OkHttp → Python/MCP）。
- Python 工具实现：`genie-tool/genie_tool/tool/`
  - `code_interpreter.py`、`report.py`、`nl2sql.py`、`plan_sop.py`、`analysis_component/schema_data.py` 等。
- 配置中枢：`genie-backend/src/main/resources/application.yml`
  - LLM provider、Agent 提示词、工具签名、服务 URL（`code_interpreter_url`/`deep_search_url`/`data_analysis_url`/`mcp_client_url`）。

【Tool 注入入口：buildToolCollection（源码级结论）】
- 位置：`genie-backend/src/main/java/com/jd/genie/controller/GenieController.java#buildToolCollection`
- 注入逻辑：
  - 硬编码分支：`outputStyle == "dataAgent"` 时加入 `ReportTool` 与 `DataAnalysisTool`；否则至少注入 `FileTool`
  - 配置分支：从 `genieConfig.getMultiAgentToolListMap()`（源自 `application.yml`）加载并动态注入 `CodeInterpreterTool`、`ReportTool`、`DeepSearchTool`、`DataAnalysisTool` 等
  - MCP 注入：遍历 `genieConfig.getMcpServerUrlArr()`，通过 `McpTool.listTool(server)` 拉取外部 MCP 工具清单并加入 `ToolCollection`

## 5. 任务/状态与编排（Plan-Execute / ReAct）

- Planner（最多 5 子任务）：通过 `PlanningTool`（命令 `create/mark_step/finish`）记录任务列表与状态（not_started/in_progress/completed/blocked）。
- Executor：Reasoning→Tool Selection→Tool Execution→Observe/Reflect；`max_steps` 默认为 40；输出流式事件（messageType: plan/tool_result/report/code/html/...）。
- React：Think（≤200字符）→Act（工具或 Finish）→Observe，循环直至完成。

【现状结论｜DAG/并发执行】
- 文档宣称存在“高并发 DAG 执行引擎”，但在 Java 后端未定位到明确的 DAG/拓扑调度实现类；现有链路更接近“顺序单步 + 线程池提交”的执行（如 `GenieController.AutoAgent` 使用 `ThreadUtil.execute`），依赖在 Agent 层的循环与工具调用推进流程。
- 对 MOYAN：若需可视可控的拓扑并发与回滚/重试/幂等，建议自研/接入任务图引擎（状态机/DAG）并将 Agent step 抽象为节点；保持与现有 ReAct/Plan-Execute 兼容。

对 MOYAN 的启示：
1) 将 Control Agent 的“被动”请求优先走 ReAct（快响应），复杂任务切换 Plan-Execute（稳定产物）；
2) 以配置热更化（prompt/step/model）驱动迭代；
3) SSE 事件与 UI 渲染模板化（减少前端偶发差异）。

## 6. 工具系统（Tool/Skill）

- Java 侧协议极简：`BaseTool` 抽象 + `ToolCollection` 嵌入（含 MCP 注入），方便 MOYAN 将 CAL Gateway/硬件控制/API 工具模块纳入同一抽象。
- Python 侧强算力与 I/O：Code Interpreter（授权库+文件限制）、Report（模板+token 预算）、Deep Search（多源+截断）、NL2SQL/TableRAG。
- 风险：参数/Schema 校验欠缺、缺白名单频控、缺统一熔断退避与审计。

对 MOYAN 的建议：
- 将 `toParams()` 强化为 JSON Schema（或 Pydantic/typed schema），并在网关侧做白名单、必填校验；
- 引入 Resilience4j 提供 `timeout/retry/backoff/circuit breaker/bulkhead` 策略统一托底；
- 工具调用全链路埋点（metrics：时延/错误率/熔断；tracing：controller→agent→tool→外部）。

【HTTP 客户端封装（源码级结论）】
- 工具与 LLM/搜索的 HTTP 调用主要基于 OkHttp：
  - 工具类：`genie-backend/src/main/java/com/jd/genie/agent/util/OkHttpUtil.java`
    - `getOkHttpClient()`：默认 connectTimeout≈30s、readTimeout≈60s、writeTimeout≈10s（依据 Deep Wiki 提取）；
    - `getSseOkHttpClient()`：SSE 客户端 readTimeout=0（不超时）；
    - `createClient(connect, read, write)`：自定义超时；
  - 各 Tool 适配器（如 `CodeInterpreterTool`/`DeepSearchTool`/`ReportTool`）与 `LLM` 类内部亦可直接创建 OkHttpClient，常见超时为 60s/300s，Report 可能更长（600s）。
- 暂未发现全局重试/拦截器；局部存在一次重试（如 TableRagService 相关）。

【工具调用与请求体（源码级结论）】
- CodeInterpreterTool
  - 方法：`callCodeAgentStream`
  - 请求体：`CodeInterpreterRequest{ requestId, query, task, fileNames, stream, ... }`
  - 超时：connect 60s / read 300s / write 300s / call 300s
- DeepSearchTool
  - 方法：`callDeepSearchStream`
  - 请求体：`DeepSearchRequest`（JSON 字段通过 `toJSONString` 序列化，包含 query 及分页/截断相关）
  - 超时：同上（300s）
- ReportTool
  - 方法：`callCodeAgentStream`（与 CodeInterpreter 相同通道）
  - 请求体：`CodeInterpreterRequest{ requestId, query, task, fileNames, fileName, fileDescription, stream, contentStream, streamMode, fileType, templateType }`
  - 超时：connect 60s / read 600s / write 600s / call 600s
- DataAnalysisTool
  - 方法：`callAutoAnalysisStream`
  - 请求体：`DataAnalysisRequest{ request_id, erp, task, modelCodeList, businessKnowledge }`
  - 超时：connect 60s / read 300s / write 300s / call 300s

【LLM 直连（源码级结论）】
- 方法：`callOpenAI(params)`（默认 300s）、`callOpenAIFunctionCallStream(...)`（connect/read/write 300s）
- 说明：两者直接 `new OkHttpClient.Builder()` 设置超时，未复用 `OkHttpUtil`；建议在 MOYAN 统一改造为可观测+治理的 HTTP 工厂。


## 7. 记忆/RAG（与视觉长期记忆中枢对齐）

- Joy 的 TableRAG/NL2SQL/诊断分析具备结构化检索—分析—可视化流水线；但“跨任务工作流记忆/工具进化”更多停留在文档层。
- MOYAN 需要：统一 MemoryPort（Qdrant+Neo4j），提供 `memory.search`（ANN→图→重排）与 `memory.write`（事实/偏好/场景）接口；在报告/回答/工具选择中注入记忆回填与偏好路由。

落地建议：
1) 在 Joy 的 Deep Search/Report/NL2SQL 前后置 MemoryPort hook：召回→压缩→模板变量（facts/preferences/rules）；
2) 将“工具进化”改造为“工具组合学习 + 记忆写回”，以实际调用链作为新 SOP/Playbook 的来源；
3) 统一“文件产物”与“记忆条目”的关联，便于追溯与复用（run_id + user_id + memory_domain）。

【Java↔Python DataAgent 调度链路（源码级结论）】
- Controller：`GenieController` 接入请求 → 选定 Handler 流（见 MultiAgentServiceImpl）
- Tool 注入：`buildToolCollection` 若 `outputStyle==dataAgent` 注入 `DataAnalysisTool`
- DataAnalysisTool：`execute` → `callAutoAnalysisStream`（HTTP 至 `autobots.autoagent.data_analysis_url + /v1/tool/auto_analysis`）
- DataAgentService（数据侧）
  - 先 `TableRagService.tableRag(req)`（异常时一次重试；为空兜底为 DB schema）
  - 再 `Nl2SqlService.runNL2SQLSync|Sse(req, emitter)`（OkHttpUtil.postJsonBody/requestSse；错误抛出、记录失败，无全局重试）
- URL 配置键位：
  - `autobots.data-agent.agentUrl`（Java 侧 NL2SQL/TableRAG 根路径）
  - `autobots.autoagent.data_analysis_url`（Python 自动分析根路径）

## 8. 配置与可扩展（Config/Plugin/路由）

- YAML 驱动 Agent/工具/LLM/URL；工具签名与行为均可配置化，这是快速对齐 MOYAN 的优势点。
- 建议在 MOYAN 增加“动态配置接口”：在线热更 prompt/模型/工具权重与开关；结合灰度、A/B 扩展。

## 9. 可靠性与可观测（需要补齐）

- 现状：OkHttp 层面超时齐备，但缺统一重试/熔断/退避/舱壁；日志为 Slf4j 零散点埋；无显式 Micrometer/OTel。
- MOYAN 方案：
  - Resilience4j：按外部域（LLM、Search、CAL、MemoryPort）配置超时/重试/熔断/退避；
  - Micrometer + OTel：统一指标（qps/latency/error/circuit）与 trace（controller→agent→tool→外部），Prom/Grafana 集成到既有 SRE 面板；
  - SSE 健康：心跳/重连/背压（消息聚合阈值）策略落地。

### 战役层：可靠性与观测蓝图（MOYAN 方案细化）

- 断路器与退避
  - 针对域：`llm`, `deep_search`, `data_analysis`, `cal_gateway`, `memory_port`
  - 策略：`timeout`（p95×1.5 默认）、`retry`（指数退避，max=3，幂等请求启用）、`circuit`（error_rate>30%/rolling 60s）、`bulkhead`（并发阈值/队列阈值）
- 指标（Micrometer）
  - `agent.request.count`, `agent.request.latency`, `agent.tool.call.count`, `agent.tool.call.latency`, `agent.sse.events`, `agent.sse.silence.seconds`, `agent.file.generated`
  - 维度：`agentType`, `toolName`, `domain`, `status`, `model`, `endpoint`
- Trace（OTel）
  - span：`controller.query` → `agent.run` → `tool.execute` → `http.call`（外部），附带 `requestId/eventId` 与 `fileName`
- 日志（结构化）
  - 统一 `traceId/requestId/run_id/user_id/memory_domain`；产物与事件一一对应
- 配置建议键位
  - `moyan.resilience.<domain>.{timeoutMs,retry,maxAttempts,backoffMs,circuit.errorRate}`
  - `moyan.sse.{heartbeatIntervalMs,maxSilenceMs,backpressure.batchSize,reconnectDelayMs}`
  
注：示例配置与面板骨架移至附录《appendix-01-Contracts_SSE_and_Tool_Schema.md》A.4。

## 10. 数据契约与最小跑通（供 MOYAN 复用）

- 入口请求（示例，具体字段以后续深挖源码为准）：
```json
{
  "requestId": "r-001",
  "user": "u-123",
  "query": "请以 HTML 形式总结今日客厅设备事件并生成操作建议",
  "deepThink": false,
  "outputStyle": "html"
}
```
- SSE 事件（简化示例）：
```json
{
  "requestId": "r-001",
  "isFinal": false,
  "messageType": "tool_result",
  "toolResult": {"toolName": "deep_search_tool", "toolParam": {"query": "..."}, "toolResult": "..."},
  "resultMap": {"fileInfo": [{"fileName": "报告.html", "domainUrl": "http://..."}]}
}
```
- 本地最小跑通：`/web/api/v1/gpt/queryAgentStreamIncr`（SSE），按 `outputStyle` 选择 HTML/MD/PPT/表格；报告/代码/数据文件会作为产物在事件中返回链接。

### 战术层：契约清单（建议版占位）

- SSE 事件 schema（建议统一字段）
  - 通用：`requestId: string`，`eventId?: string`，`timestamp: number`，`messageType: enum{plan,tool_result,code,markdown,html,data_analysis,report,summary,error}`，`isFinal: boolean`
  - 负载：
    - `plan?: { steps: [...], status: enum, current?: number }`
    - `toolResult?: { toolName: string, toolParam: object, toolOutput: string|object }`
    - `files?: [{ fileName: string, domainUrl: string, mime?: string, size?: number }]`
    - `summary?: string`
    - `error?: { code: string, message: string, cause?: string }`

- Tool 参数 JSON Schema（示例）
```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "report_tool": {
      "type": "object",
      "properties": {
        "fileType": {"enum": ["html", "markdown", "ppt"]},
        "fileName": {"type": "string"},
        "fileDescription": {"type": "string"},
        "task": {"type": "string"}
      },
      "required": ["fileType", "fileName", "task"]
    }
  }
}
```

- 错误码与降级矩阵（建议）
  - `TOOL_TIMEOUT` → 重试（幂等）→ 切换备选工具 → 回退纯文本回答
  - `LLM_RATE_LIMIT` → backoff 重试 → 切换模型 → 降级模板回答
  - `MEMORY_PORT_UNAVAILABLE` → 跳过记忆回填 → 保持主流程可用
  - `FILE_TOO_LARGE` → 截断/分块 → 引导用户或后台异步

### 战术层：数据模型与事件类型（源码级结论）

- 请求模型
  - `com.jd.genie.model.req.AgentRequest`
    - 字段：`requestId:string, erp:string, query:string, agentType:int, basePrompt:string, sopPrompt:string, isStream:boolean, messages:List<Message>, outputStyle:string`
    - `Message`：`role, content, commandCode, uploadFile:List<FileInformation>, files:List<FileInformation>`
  - `com.jd.genie.model.req.GptQueryReq`
    - 字段：`query, sessionId, requestId, deepThink:int, outputStyle:string, traceId, user`

- 响应模型（SSE 事件载荷）
  - `com.jd.genie.model.response.AgentResponse`
    - 字段：`requestId, messageId, isFinal:boolean, messageType:string, digitalEmployee, messageTime, planThought, plan, task, taskSummary, toolThought, toolResult, resultMap:Map<String,Object>, result, finish:boolean, ext:Map<String,String>`
    - 内部类 `Plan`：`title, stages:List<String>, steps:List<String>, stepStatus:List<String>, notes:List<String>`
    - 内部类 `ToolResult`：`toolName:string, toolParam:Map<String,Object>, toolResult:string`

- SSE 事件类型（messageType）
  - 映射与定义：
    - `SSEPrinter.send(...)`（类：`genie-backend/src/main/java/com/jd/genie/agent/printer/SSEPrinter.java`）内通过 `switch(messageType)` 构造 `AgentResponse` 的不同字段（如 `toolThought/task/taskSummary/planThought/plan/toolResult/resultMap/result`）；
    - `BaseAgentResponseHandler.buildIncrResult(...)`（类：`genie-backend/src/main/java/com/jd/genie/handler/BaseAgentResponseHandler.java`）将 `AgentResponse` 投影为前端消费的 `GptProcessResult.eventData`，其中 `EventMessage.messageType` 的设置逻辑：`plan_thought`→同名，`plan`→`isInitPlan?plan:task`，`task`→同名，默认→`task`；
  - 取值（完整集）：`tool_thought, task, task_summary, plan_thought, plan, tool_result, browser, code, html, markdown, ppt, file, knowledge, deep_search, data_analysis, agent_stream, result`

- 多 Agent 处理 Handler 映射
  - `AgentHandlerConfig.handlerMap()`（类：`genie-backend/src/main/java/com/jd/genie/handler/AgentHandlerConfig.java`）装配 `EnumMap<AgentType, AgentResponseHandler>`，典型映射：
    - `PLAN_SOLVE` → `PlanSolveAgentResponseHandler`
    - `REACT` → `ReactAgentResponseHandler`
  - `AgentType`（类：`genie-backend/src/main/java/com/jd/genie/agent/enums/AgentType.java`）枚举值：`COMPREHENSIVE(1), WORKFLOW(2), PLAN_SOLVE(3), ROUTER(4), REACT(5)`；`fromCode(int)` 可据数字恢复枚举

【关键源码片段（Deep Wiki 摘要）】
- SSEPrinter.send（switch 片段摘要）
  - tool_thought → 设置 `AgentResponse.toolThought`
  - task → 设置 `AgentResponse.task`（并去除“执行顺序xx.”前缀）
  - task_summary → 若 message 为 Map：`resultMap`=Map，`taskSummary`=Map.taskSummary
  - plan_thought → 设置 `AgentResponse.planThought`
  - plan → 拷贝到 `AgentResponse.Plan`，`formatSteps()` 后设为 `AgentResponse.plan`
  - tool_result → `AgentResponse.toolResult = (ToolResult)message`
  - browser/code/html/markdown/ppt/file/knowledge/deep_search/data_analysis → `resultMap`=JSON.parse(message)+`agentType`
  - agent_stream → `result`=message
  - result → 根据 message 类型填充 `result/resultMap` + `agentType`

- BaseAgentResponseHandler.buildIncrResult（EventMessage.messageType 规则）
  - plan_thought → messageType=plan_thought
  - plan → 若 `eventResult.isInitPlan()` → plan；否则 task
  - task → task；默认 → task
  - 最终：`resultMap.put("eventData", JSON(EventMessage))` → 作为 SSE data 帧

#### 工具与数据侧 DTO（类路径与字段）

- CodeInterpreterRequest（类：`com.jd.genie.agent.dto.CodeInterpreterRequest`）
  - `requestId, query, task, fileNames:List<String>, originFileNames:List<FileInfo>, fileName, fileDescription, fileType, stream:Boolean, contentStream:Boolean, streamMode:Map<String,Object>, templateType`
  - `FileInfo{ fileName, originFileName, originOssUrl }`

- DeepSearchRequest（Java 类：`com.jd.genie.agent.dto.DeepSearchRequest`）
  - `request_id, query, erp, agent_id, optional_configs:Map, src_configs:Map, scene_type, stream:Boolean, content_stream:Boolean`
  - Python 侧同名模型还含 `max_loop, search_engines, stream_mode` 等（供对齐参考）

- DataAnalysisRequest（类：`com.jd.genie.agent.dto.DataAnalysisRequest`）
  - `request_id, erp, task, modelCodeList:List<String>, businessKnowledge, max_steps:Int(默认20), stream:Boolean(默认true)`

- NL2SQLReq（类：`com.jd.genie.data.dto.NL2SQLReq`）
  - `requestId, query, modelCodeList:List<String>, schemaInfo:List<ChatModelInfoDto>, currentDateInfo:String, traceId, recallType:String, stream:Boolean(true), userInfo:String, dbType:String, useVector:boolean, useElastic:boolean`

- TableRAG / 模型元数据相关
  - ChatSchemaDto（类：`com.jd.genie.data.dto.ChatSchemaDto`）：`modelCode, columnId, columnName, columnComment, fewShot, dataType, synonyms, vectorUuid, defaultRecall:int, analyzeSuggest:int`
  - ChatModelSchema（类：`com.jd.genie.entity.ChatModelSchema`）：同上 + `id:Long, yn:Integer`
  - ChatQueryData（类：`com.jd.genie.data.dto.ChatQueryData`）：`question, dataList:List<Map>, columnList:List<ChatQueryColumn>, filters:List<ChatQueryFilter>, modelCode, modelName, loadSucceed:Boolean, errorMessage, querySqlList:List<String>, limit:int, dimCols:List<String>, measureCols:List<String>, nl2sqlResult, id`
  - ChatModelInfoDto（类：`com.jd.genie.data.dto.ChatModelInfoDto`）：`modelCode, modelName, ...`

### 战术层：可靠性与配置键（GenieConfig/DataAgentConfig 摘要）

- GenieConfig（类：`com.jd.genie.config.GenieConfig`）
  - `autobots.autoagent.code_interpreter_url`（默认 `http://127.0.0.1:1601`）
  - `autobots.autoagent.deep_search_url`（默认 `http://127.0.0.1:1601`）
  - `autobots.autoagent.knowledge_url`（默认 `http://127.0.0.1:1601`）
  - `autobots.autoagent.data_analysis_url`（默认 `http://127.0.0.1:1601`）
  - `autobots.autoagent.mcp_client_url`（默认 `http://127.0.0.1:8188`）
  - `autobots.multiagent.sseClient.readTimeout`（默认 `1800` 秒）
  - `autobots.multiagent.sseClient.connectTimeout`（默认 `1800` 秒）
  - `autobots.autoagent.tool_list` → `getMultiAgentToolListMap(): Map<String,String>`（默认 `{}`；实际默认工具可能在 Controller 设置为 "search,code,report"）

- DataAgentConfig（类：`com.jd.genie.config.data.DataAgentConfig`）
  - `@ConfigurationProperties(prefix = "autobots.data-agent")`
  - `agentUrl`（默认 `http://127.0.0.1:1601`）
  - `modelList: List<DataAgentModelConfig>`, `qdrantConfig`, `dbConfig`, `esConfig`

- 多 Agent 服务方法（分发）
  - `MultiAgentServiceImpl.searchForAgentRequest(GptQueryReq gptQueryReq, SseEmitter sseEmitter)`：将 `GptQueryReq` 转换为 `AgentRequest`，并调用 `handleMultiAgentRequest`
  - `MultiAgentServiceImpl.handleMultiAgentRequest(AgentRequest autoReq, SseEmitter sseEmitter)`：根据 `AgentType` 从 `handlerMap` 选取对应 `AgentResponseHandler`，期间多次 `sseEmitter.send(...)` 推送心跳/增量数据

【对 MOYAN 的映射】
- 建议在“战术层”固定统一契约：
  - 将 messageType 作为枚举常量并对照 UI 渲染类型；
  - 对 Tool 参数采用 JSON Schema，集中校验与治理；
  - 统一错误码/降级策略与前端展示；
  - 为所有 SSE 事件补齐 `eventId/timestamp` 等元数据，便于追踪。

## 11. 可借鉴清单（按优先级）

P0（直接引入）
- 双轨编排：ReAct 快速交互 + Plan-Execute 稳定产物（配置化 prompt/steps/model）
- 工具解耦：Java 控制面 + Python 算子/工具面；工具签名在 YAML 中统一呈现
- SSE 事件流模板：统一 event/messageType，前端渲染组件化（代码/搜索/报告/数据分析）

P1（一并落地）
- 工具治理：JSON Schema 参数校验 + 白名单/频控/冷却 + 安全沙箱（CPU/内存/时长/文件）+ 审计
- 可靠性/观测：Resilience4j + Micrometer/OTel 全链路埋点与面板
- MemoryPort 接入：召回-压缩-提示一体化；工具组合学习→SOP 进化→记忆写回

P2（中期演化）
- 动态配置中心：在线热更 prompt/模型/工具权重与开关 + 灰度/分群路由
- 任务图/并发引擎：DAG/状态机的代码化与可视化（拓扑/优先级/回滚）

## 12. 待补充的源码细节（下一轮 Deep Wiki 提问项）

1) （已更新）DAG 引擎：当前未见明确实现类，如有隐藏实现再确认；补充我们自研/接入方案与接口；
2) `GenieController.buildToolCollection()` 完整注入过程与 `GptProcessServiceImpl.queryMultiAgentIncrStream` 核心流程；
3) HTTP 客户端封装（OkHttp 工厂/拦截器）与超时/重试策略；
4) `GptQueryReq/AgentRequest/AgentResponse` 精确字段与事件类型枚举；
5) DataAgent 在 Java 侧的调度入口与失败兜底；
6) 统一可靠性与观测的实现位（如无则给出落地计划）。

### 战役层：DAG/状态机引擎接入建议（MOYAN）

- 节点抽象：`Step{id, type(plan|act|tool|io), inputSchema, outputSchema, timeout, retry}`
- 依赖：`Edge{from, to, condition}`，拓扑与条件路由结合（基于工具成功/失败/人工确认）
- 执行器：分层队列+权重调度；支持“并行工具调用 + 聚合/选择”模式
- 回滚与幂等：节点支持 `rollback()`；幂等键为 `{requestId, stepId}`
- 可视化：拓扑与实时状态（SSE 消息携带 `stepId/state/progress`）
- 与现状兼容：ReAct/Plan-Execute 作为高层策略，底层 step 调用封装为节点

### 战役层：安全与沙箱（MOYAN）

- Code Interpreter：资源/时长/文件/网络四维限制；产物与代码审计（存 run_id 及摘要）
- 工具白名单/频控/冷却：按 `toolName`+`user/domain` 配置；审计：调用时间/参数/产物/耗时
- 输入校验：Tool 参数以 JSON Schema 校验（必填/类型/范围）；拒绝非法参数
- 文件治理：扩展名白名单/大小上限/路径隔离；临时产物 TTL 清理

### 战术层：接口与 Schema 附录索引

- 统一 SSE 事件 schema 与 Tool JSON Schema、错误码/降级与可靠性、安全建议等详见：
  - `appendix-01-Contracts_SSE_and_Tool_Schema.md`

---

### 版本记录
- v0.1（2025-09-30）：首轮骨架报告：架构映射/编排/工具/记忆/可靠性/数据契约/借鉴清单；待补源码细节列出。
