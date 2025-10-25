# Control Agent：Agent 运行流程与多Agent架构（深度解读）
> Archived (moved from docs/ on 2025-10-03)

> 提示：本文件为节点/组件层面的深度解读与示例。总体架构、统一数据流与约束请参阅《1-Unified_Architecture.md》。

## 一、概述与架构定位

Control Agent 本质上是一个 **LLM 驱动的 ReAct Agent**，使用 LangGraph 构建推理-行动循环。根据任务复杂度，支持三种工作模式：

```mermaid
graph LR
    subgraph "工作模式"
        MODE1[单Agent模式<br/>简单查询与直接响应]
        MODE2[工具调用模式<br/>Memory + Device Tools]
        MODE3[多Agent协作模式<br/>复杂任务委托]
    end

    REQUEST[用户请求] --> ROUTER{复杂度?}

    ROUTER -->|简单| MODE1
    ROUTER -->|中等| MODE2
    ROUTER -->|复杂| MODE3

    MODE1 --> RESPOND[生成响应]
    MODE2 --> RESPOND
    MODE3 --> RESPOND

    style MODE3 fill:#FF9800
    style ROUTER fill:#2196F3
```

**三种模式对比**：

| 模式 | 适用场景 | 涉及组件 | 响应时间 |
|------|---------|---------|---------|
| **单Agent** | 信息查询、状态获取 | LLM + Memory检索 | < 1s |
| **工具调用** | 设备控制、记忆写入 | LLM + Tools (Memory/Device) | 1-3s |
| **多Agent** | 复杂计划、风险分析、场景编排 | 主控Agent + 专家子Agent池 | 3-10s |

## 二、LangGraph 核心流程

### 2.1 整体流程图

```mermaid
graph TB
    START([接收请求]) --> MODE_SELECT{模式选择}

    MODE_SELECT -->|单Agent| RETRIEVE[Retriever Node<br/>记忆检索]
    MODE_SELECT -->|多Agent| ORCHESTRATOR[Orchestrator Node<br/>任务分派]

    RETRIEVE --> BUILD_CTX[ContextBuilder Node<br/>构建上下文]
    BUILD_CTX --> REASONER[Reasoner Node<br/>LLM推理]

    REASONER --> DECISION{决策类型?}

    DECISION -->|工具调用| TOOL_CALL[ToolExecutor Node<br/>执行工具]
    DECISION -->|需要确认| CONFIRM[ConfirmationGate Node<br/>请求确认]
    DECISION -->|直接响应| RESPOND[Responder Node<br/>生成响应]
    DECISION -->|委托子任务| DELEGATE[SubAgent Delegator<br/>分派子Agent]

    TOOL_CALL --> REASONER
    DELEGATE --> AGGREGATOR[Result Aggregator<br/>结果聚合]
    AGGREGATOR --> REASONER

    CONFIRM --> WAIT{等待确认}
    WAIT -->|同意| REASONER
    WAIT -->|拒绝| RESPOND

    ORCHESTRATOR --> PARALLEL[并行子Agent执行]
    PARALLEL --> AGGREGATOR

    RESPOND --> PERSIST[Persist Node<br/>持久化会话]
    PERSIST --> END([返回结果])

    style ORCHESTRATOR fill:#FF9800
    style DELEGATE fill:#FF9800
    style REASONER fill:#2196F3
    style RESPOND fill:#4CAF50
```

### 2.2 节点职责定义

| 节点 | 输入 | 输出 | 核心职责 |
|-----|------|------|---------|
| **Retriever** | `request.intent` | `memory_context` | 从Memory检索相关上下文（三键过滤） |
| **ContextBuilder** | `memory_context` + `conversation_history` | `llm_context` | 构建LLM Prompt（应用滑动窗口） |
| **Reasoner** | `llm_context` | `next_action` + `tool_calls` / `response_text` | LLM推理与决策（Tool Calling） |
| **ToolExecutor** | `tool_calls` | `tool_results` | 执行Memory/Device工具 |
| **Orchestrator** | `request` | `subtasks[]` | 任务拆解与子Agent分派（多Agent模式） |
| **SubAgent Delegator** | `subtask` | `subtask_result` | 委托子任务给专家Agent |
| **Result Aggregator** | `subtask_results[]` | `aggregated_result` | 聚合多个子Agent结果 |
| **ConfirmationGate** | `confirmation_request` | `confirmation_response` | 等待用户确认（高风险操作） |
| **Responder** | `reasoning` / `tool_results` | `response_text` | 生成自然语言响应 |
| **Persist** | `session_state` | `version` | 持久化会话状态 |

## 三、上下文工程详解

### 3.1 Memory → LLM Context 转换流程

```mermaid
graph TB
    subgraph "1. Memory 检索"
        MEM_IN[用户请求<br/>intent] --> MEM_FILTER[构建三键过滤器<br/>user_id/memory_domain/run_id]
        MEM_FILTER --> MEM_SEARCH[Memory.search<br/>topk=20, expand_graph=True]
        MEM_SEARCH --> MEM_OUT[MemorySlice<br/>hits/neighbors/hints]
    end

    subgraph "2. 关键信息提取"
        MEM_OUT --> EXTRACT_ENT[提取实体<br/>设备/位置/时间]
        MEM_OUT --> EXTRACT_PREF[提取偏好<br/>亮度/温度/习惯]
        MEM_OUT --> EXTRACT_ACT[提取历史动作<br/>成功/失败记录]

        EXTRACT_ENT --> INFO_POOL[信息池]
        EXTRACT_PREF --> INFO_POOL
        EXTRACT_ACT --> INFO_POOL
    end

    subgraph "3. 对话历史处理"
        HISTORY_RAW[原始对话历史<br/>30+ messages] --> SLIDE_WIN[滑动窗口<br/>重要性+FIFO]
        SLIDE_WIN --> TOKEN_CHECK{Token < 4000?}
        TOKEN_CHECK -->|是| HISTORY_FINAL[精简历史]
        TOKEN_CHECK -->|否| SUMMARIZE[LLM摘要压缩]
        SUMMARIZE --> HISTORY_FINAL
    end

    subgraph "4. Prompt 组装"
        SYS_TMPL[系统提示模板] --> PROMPT_BUILD[Prompt Builder]
        INFO_POOL --> PROMPT_BUILD
        HISTORY_FINAL --> PROMPT_BUILD
        USER_MSG[当前用户消息] --> PROMPT_BUILD
        TOOLS_DEF[工具定义] --> PROMPT_BUILD

        PROMPT_BUILD --> FINAL_PROMPT[完整 LLM Context<br/>system + memory + history + tools + user]
    end

    style MEM_SEARCH fill:#2196F3
    style SLIDE_WIN fill:#FF9800
    style PROMPT_BUILD fill:#4CAF50
```

**关键转换步骤**：

1. **Memory检索** → 基于三键（user_id/memory_domain/run_id）检索相关记忆
2. **信息提取** → 从MemorySlice中提取：
   - 实体（设备、位置）
   - 偏好（亮度、温度设定）
   - 历史动作（成功/失败记录）
3. **历史压缩** → 应用滑动窗口（详见3.2）
4. **Prompt组装** → 按固定结构组装：
   ```text
   [System Prompt]
   **Relevant Memory Context:**
   - Entity: light.living_room (last used: brightness=80%)
   - Preference: User prefers warm light in evening

   [Conversation History]
   - User: Turn on the lights
   - Assistant: I've turned on the living room lights at 80%.

   [Tools Available]
   - memory.search(query, filters)
   - device.execute(action)

   [Current User Message]
   Make them brighter
   ```

### 3.2 滑动窗口运行机制

```mermaid
graph TB
    subgraph "输入：原始历史"
        HIST_RAW[原始对话历史<br/>例：30条消息]
    end

    subgraph "Step 1: 重要性筛选"
        HIST_RAW --> FILTER_IMP[提取重要消息]
        FILTER_IMP --> IMP_LIST[重要消息列表<br/>- 用户确认<br/>- 错误记录<br/>- 关键决策]
    end

    subgraph "Step 2: FIFO 选择"
        HIST_RAW --> FIFO[保留最近N条<br/>默认：20条]
        FIFO --> RECENT_LIST[最近消息列表]
    end

    subgraph "Step 3: 合并去重"
        IMP_LIST --> MERGE[合并 + 去重]
        RECENT_LIST --> MERGE
        MERGE --> COMBINED[合并后列表<br/>按时间排序]
    end

    subgraph "Step 4: Token 截断"
        COMBINED --> TOKEN_EST[估算总Token<br/>1 token ≈ 4 char]
        TOKEN_EST --> TOKEN_CMP{Token <= 4000?}
        TOKEN_CMP -->|是| FINAL_OUT[最终历史]
        TOKEN_CMP -->|否| TRUNCATE[从尾部截断]
        TRUNCATE --> TRUNC_CHECK{仍超限?}
        TRUNC_CHECK -->|否| FINAL_OUT
        TRUNC_CHECK -->|是| SUMMARIZE[LLM摘要压缩<br/>保留最近5条原始]
        SUMMARIZE --> FINAL_OUT
    end

    subgraph "输出：精简历史"
        FINAL_OUT --> OUT_FORMATTED[格式化输出<br/>满足Token预算]
    end

    style FILTER_IMP fill:#2196F3
    style FIFO fill:#FF9800
    style SUMMARIZE fill:#f44336
    style FINAL_OUT fill:#4CAF50
```

**滑动窗口策略详解**：

| 阶段 | 输入 | 处理逻辑 | 输出 |
|-----|------|---------|------|
| **重要性筛选** | 全部历史 | 提取 `importance >= 0.8` 或 `role=tool` 或包含 "confirmation" | 重要消息列表 |
| **FIFO选择** | 全部历史 | 保留最近 N 条（默认20） | 最近消息列表 |
| **合并去重** | 两个列表 | 按 message_id 去重，时间排序 | 合并列表 |
| **Token截断** | 合并列表 | 从最新消息累加，超限则截断 | 截断列表 |
| **摘要压缩** | 截断列表（仍超限） | 旧消息→摘要，保留最近5条原始 | 最终历史 |

### 3.3 Token 预算分配

```mermaid
%%{init: {'theme':'base', 'themeVariables': { 'pieStrokeWidth': '2px'}}}%%
pie title Token 预算分配 (总计 8K)
    "系统提示" : 500
    "Memory上下文" : 2000
    "对话历史" : 4000
    "当前消息" : 500
    "响应预留" : 1000
```

**预算分配原则**：

1. **固定分配**：
   - 系统提示：500 tokens（角色定义、工具列表、指南）
   - 当前消息：500 tokens（用户输入）
   - 响应预留：1000 tokens（LLM输出空间）

2. **动态分配**：
   - Memory上下文：最多2000 tokens
     - 若Memory检索结果 < 2000，剩余空间给对话历史
     - 若超限，调用LLM摘要压缩
   - 对话历史：最多4000 tokens
     - 应用滑动窗口策略
     - 可从Memory上下文借用未使用空间

3. **超限处理**：
   ```text
   如果 total_tokens > 8000:
     1. 压缩Memory上下文（调用LLM摘要）
     2. 应用对话历史滑动窗口
     3. 如果仍超限 → 缩短对话历史到最近5条 + 摘要
   ```

## 四、多Agent架构扩展

### 4.1 主从架构设计

```mermaid
graph TB
    subgraph "主控层 (Orchestrator)"
        MAIN[Control Agent<br/>主控Agent]
        ROUTER[Task Router<br/>任务路由器]
        AGGREGATOR[Result Aggregator<br/>结果聚合器]
    end

    subgraph "子Agent池 (Expert Agents)"
        PLANNER[PlannerAgent<br/>计划生成专家]
        RISK[RiskAgent<br/>风险评估专家]
        DEVICE[DeviceAgent<br/>设备控制专家]
        MEMORY[MemoryAgent<br/>记忆管理专家]
        SCENE[SceneAgent<br/>场景编排专家]
    end

    subgraph "工具层 (Tools)"
        MEM_TOOL[Memory Tools]
        DEV_TOOL[Device Tools]
    end

    MAIN --> ROUTER
    ROUTER -->|复杂计划任务| PLANNER
    ROUTER -->|风险评估任务| RISK
    ROUTER -->|设备控制任务| DEVICE
    ROUTER -->|记忆查询任务| MEMORY
    ROUTER -->|场景编排任务| SCENE

    PLANNER --> AGGREGATOR
    RISK --> AGGREGATOR
    DEVICE --> AGGREGATOR
    MEMORY --> AGGREGATOR
    SCENE --> AGGREGATOR

    AGGREGATOR --> MAIN

    DEVICE --> DEV_TOOL
    MEMORY --> MEM_TOOL

    style MAIN fill:#4CAF50
    style ROUTER fill:#2196F3
    style PLANNER fill:#FF9800
    style RISK fill:#f44336
```

**架构特点**：

- **单一入口**：所有请求由主控Agent接收
- **任务路由**：根据任务类型与复杂度分派给专家Agent
- **并行执行**：独立子任务可并行处理
- **结果聚合**：统一收集子Agent结果并合成最终响应

### 4.2 子Agent角色定义

#### 4.2.1 PlannerAgent（计划生成专家）

```mermaid
graph LR
    IN[输入：用户意图<br/>+ Memory上下文] --> PARSE[意图解析]
    PARSE --> MAP[设备映射]
    MAP --> INFER[动作推理]
    INFER --> DEP[依赖分析]
    DEP --> OUT[输出：ExecutionPlan<br/>动作序列 + 执行顺序]

    style INFER fill:#4CAF50
```

**接口定义**：
```python
class PlannerAgentInput(BaseModel):
    intent: str
    memory_context: Dict[str, Any]
    device_states: Dict[str, Any]
    user_preferences: Dict[str, Any]

class PlannerAgentOutput(BaseModel):
    plan: ExecutionPlan  # 见02-Data_Flow.md
    reasoning: str
    confidence: float
```

**职责**：
- 意图解析与实体提取
- 设备映射与动作推理
- 依赖关系分析（构建DAG）
- 生成可执行计划（包含回滚策略）

#### 4.2.2 RiskAgent（风险评估专家）

```mermaid
graph LR
    IN[输入：ExecutionPlan<br/>+ 上下文] --> ANALYZE[风险分析]
    ANALYZE --> FACTOR1[动作风险<br/>high/medium/low]
    ANALYZE --> FACTOR2[设备类型<br/>安防/普通]
    ANALYZE --> FACTOR3[时间风险<br/>深夜/白天]
    ANALYZE --> FACTOR4[用户在场<br/>是/否]

    FACTOR1 & FACTOR2 & FACTOR3 & FACTOR4 --> SCORE[风险评分<br/>0-10]
    SCORE --> DECISION[决策建议<br/>需要/不需要确认]
    DECISION --> OUT[输出：RiskAssessment]

    style SCORE fill:#f44336
```

**接口定义**：
```python
class RiskAgentInput(BaseModel):
    plan: ExecutionPlan
    context: Dict[str, Any]  # 时间、位置、用户状态

class RiskAgentOutput(BaseModel):
    assessment: RiskAssessment  # 见02-Data_Flow.md
    requires_confirmation: bool
    recommended_actions: List[str]
```

**职责**：
- 多维度风险分析（动作/设备/时间/用户）
- 风险评分与等级判定
- 确认需求判断
- 缓解措施建议

#### 4.2.3 DeviceAgent（设备控制专家）

```mermaid
graph LR
    IN[输入：Action] --> VALIDATE[参数验证]
    VALIDATE --> EXECUTE[执行动作<br/>通过CAL Gateway]
    EXECUTE --> RETRY{需要重试?}
    RETRY -->|是| BACKOFF[指数退避]
    BACKOFF --> EXECUTE
    RETRY -->|否| VERIFY[验证最终状态]
    VERIFY --> OUT[输出：ActionResult]

    style EXECUTE fill:#FF9800
```

**接口定义**：
```python
class DeviceAgentInput(BaseModel):
    action: Action  # 见02-Data_Flow.md
    retry_policy: Optional[RetryPolicy]

class DeviceAgentOutput(BaseModel):
    result: ActionResult
    final_state: Dict[str, Any]
    execution_time_ms: int
```

**职责**：
- 单个设备动作的执行
- 重试与错误处理（指数退避）
- 执行结果验证
- 最终状态获取

#### 4.2.4 MemoryAgent（记忆管理专家）

```mermaid
graph LR
    IN[输入：操作类型<br/>+ 参数] --> ROUTE{操作?}
    ROUTE -->|search| SEARCH[智能检索<br/>三键过滤 + 图扩展]
    ROUTE -->|write| WRITE[批量写入<br/>+ 关系建立]
    ROUTE -->|update| UPDATE[更新记忆<br/>+ 版本控制]

    SEARCH --> OUT[输出：结果]
    WRITE --> OUT
    UPDATE --> OUT

    style SEARCH fill:#2196F3
```

**接口定义**：
```python
class MemoryAgentInput(BaseModel):
    operation: Literal["search", "write", "update", "delete", "link"]
    params: Dict[str, Any]

class MemoryAgentOutput(BaseModel):
    result: Dict[str, Any]
    version: Optional[str]
    execution_time_ms: int
```

**职责**：
- 复杂记忆查询（多跳图遍历）
- 批量写入与关系管理
- 记忆更新与版本控制
- 查询优化（缓存、索引）

#### 4.2.5 SceneAgent（场景编排专家）

```mermaid
graph LR
    IN[输入：场景名称<br/>如"回家模式"] --> LOAD[加载场景定义<br/>从Memory]
    LOAD --> RESOLVE[解析场景动作<br/>+ 参数化]
    RESOLVE --> SCHEDULE[生成时序计划<br/>串行/并行]
    SCHEDULE --> OUT[输出：场景ExecutionPlan]

    style RESOLVE fill:#9C27B0
```

**接口定义**：
```python
class SceneAgentInput(BaseModel):
    scene_name: str
    parameters: Dict[str, Any]  # 场景参数（如亮度、温度）

class SceneAgentOutput(BaseModel):
    plan: ExecutionPlan
    scene_definition: Dict[str, Any]
    estimated_duration: int
```

**职责**：
- 场景定义加载与解析
- 动作参数化（应用用户偏好）
- 时序编排（串行/并行）
- 生成可执行计划

### 4.3 Agent 编排策略

#### 4.3.1 任务分派流程

```mermaid
graph TB
    START[用户请求] --> ANALYZE[主控Agent<br/>任务分析]

    ANALYZE --> CLASSIFY{任务分类}

    CLASSIFY -->|简单查询| DIRECT[直接响应<br/>无需子Agent]
    CLASSIFY -->|单一控制| SINGLE[单Agent模式<br/>如DeviceAgent]
    CLASSIFY -->|复杂场景| MULTI[多Agent协作]

    MULTI --> DECOMPOSE[任务分解]
    DECOMPOSE --> TASK1[子任务1<br/>PlannerAgent]
    DECOMPOSE --> TASK2[子任务2<br/>RiskAgent]
    DECOMPOSE --> TASK3[子任务3<br/>DeviceAgent]

    TASK1 & TASK2 & TASK3 --> PARALLEL[并行执行<br/>asyncio.gather]

    PARALLEL --> AGGREGATE[结果聚合<br/>Aggregator]
    AGGREGATE --> VALIDATE{验证通过?}

    VALIDATE -->|是| RESPOND[生成响应]
    VALIDATE -->|否| RETRY[重试策略]
    RETRY --> MULTI

    DIRECT --> RESPOND
    SINGLE --> RESPOND

    style MULTI fill:#FF9800
    style PARALLEL fill:#4CAF50
```

**分派决策表**：

| 任务特征 | 分派策略 | 涉及子Agent |
|---------|---------|-----------|
| 简单查询（如"温度多少"） | 直接响应 | 无 |
| 单设备控制（如"开灯"） | 单Agent | DeviceAgent |
| 场景触发（如"回家模式"） | 场景Agent | SceneAgent → DeviceAgent(批量) |
| 复杂计划（如"早晨唤醒流程"） | 多Agent串行 | PlannerAgent → RiskAgent → DeviceAgent |
| 风险操作（如"解锁门"） | 多Agent+确认 | PlannerAgent → RiskAgent → ConfirmationGate → DeviceAgent |

#### 4.3.2 并行执行与结果聚合

```mermaid
sequenceDiagram
    participant Main as 主控Agent
    participant Router as 任务路由器
    participant P as PlannerAgent
    participant R as RiskAgent
    participant D as DeviceAgent
    participant Agg as 结果聚合器

    Main->>Router: 复杂任务
    Router->>Router: 任务分解

    par 并行执行
        Router->>P: 子任务1：生成计划
        Router->>R: 子任务2：风险评估
        Router->>D: 子任务3：获取设备状态
    end

    P-->>Agg: PlanResult
    R-->>Agg: RiskResult
    D-->>Agg: DeviceStates

    Agg->>Agg: 结果合并与验证
    Agg-->>Main: 聚合结果 + 下一步建议

    Main->>Main: 基于聚合结果决策
```

**聚合策略**：

1. **结果格式统一**：
   ```python
   class SubAgentResult(BaseModel):
       agent_type: str
       status: Literal["success", "failed", "partial"]
       output: Dict[str, Any]
       execution_time_ms: int
       error: Optional[ErrorInfo]
   ```

2. **合并规则**：
   - 所有子Agent成功 → 整体成功
   - 任一关键子Agent失败 → 整体失败
   - 部分失败 → 部分成功（标记失败项）

3. **依赖处理**：
   - 有依赖关系 → 串行执行（如 Planner → Risk → Device）
   - 无依赖关系 → 并行执行（如 多设备并行控制）

### 4.4 Agent 通信协议

#### 4.4.1 标准消息格式

```python
class SubAgentMessage(BaseModel):
    """子Agent通信消息"""
    # 元数据
    message_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    timestamp: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    trace_id: str  # 追踪整个请求链路

    # 发送与接收
    from_agent: str  # 发送Agent名称
    to_agent: str    # 接收Agent名称

    # 消息类型
    message_type: Literal["task", "result", "error", "query"]

    # 消息内容
    payload: Dict[str, Any]

    # 执行控制
    timeout_seconds: int = 30
    priority: int = Field(default=5, ge=1, le=10)

    # 上下文传递（可选）
    context: Optional[Dict[str, Any]] = None
```

#### 4.4.2 通信模式

```mermaid
graph TB
    subgraph "模式1: 请求-响应 (Request-Response)"
        MAIN1[主控Agent] -->|SubAgentMessage<br/>type=task| SUB1[子Agent]
        SUB1 -->|SubAgentMessage<br/>type=result| MAIN1
    end

    subgraph "模式2: 广播-聚合 (Broadcast-Aggregate)"
        MAIN2[主控Agent] -->|broadcast| SUB2A[子Agent A]
        MAIN2 -->|broadcast| SUB2B[子Agent B]
        MAIN2 -->|broadcast| SUB2C[子Agent C]

        SUB2A -->|result| AGG[聚合器]
        SUB2B -->|result| AGG
        SUB2C -->|result| AGG

        AGG -->|aggregated| MAIN2
    end

    subgraph "模式3: 管道 (Pipeline)"
        MAIN3[主控Agent] --> SUB3A[子Agent A]
        SUB3A --> SUB3B[子Agent B]
        SUB3B --> SUB3C[子Agent C]
        SUB3C --> MAIN3
    end

    style MAIN1 fill:#4CAF50
    style MAIN2 fill:#4CAF50
    style AGG fill:#FF9800
```

**协议特性**：

- **异步非阻塞**：主控Agent发送任务后立即返回，子Agent异步执行
- **超时控制**：每个消息可设置超时，超时后主控收到超时错误
- **优先级队列**：高优先级任务优先执行（如安全相关操作）
- **上下文传递**：trace_id 贯穿整个调用链，便于调试与追踪

---

## 九、P0 安全栓与工程化加强（强制落地）

本节为 04 方案的“防性能墙、防调试地狱”的 P0 级改造，目标：编排与重算隔离、去循环化、可观测一次到位。

### 9.1 进程隔离：ToolExecutor → TaskClient（必做）

原则：LangGraph 主进程只做编排；所有“重算工具”（视频/NL2SQL/CodeInterpreter 等）通过任务队列提交到独立 Worker 进程执行。

```mermaid
graph TD
  subgraph Orchestrator[编排层（LangGraph主进程）]
    R[Retriever]
    C[ContextBuilder]
    RE[Reasoner]
    TE[ToolExecutor(薄)]
  end
  subgraph Workers[工具层（独立进程池）]
    V[Video Worker]
    N[NL2SQL Worker]
    CI[CodeInterpreter Worker]
  end
  Q[(队列: Redis/NATS)]
  RE --> TE --> Q
  Q --> V
  Q --> N
  Q --> CI
  V --> Q
  N --> Q
  CI --> Q
  Q --> TE
```

接口契约（Python 原型）

```python
# modules/control_agent/types/task.py
from dataclasses import dataclass
from typing import Any, Dict, Optional, Literal

@dataclass
class TaskRequest:
    tool_name: str
    args: Dict[str, Any]
    timeout_seconds: int = 300
    trace_id: Optional[str] = None
    request_id: Optional[str] = None
    step_id: Optional[str] = None

@dataclass
class TaskHandle:
    job_id: str

@dataclass
class TaskResult:
    status: Literal["success", "timeout", "error"]
    output: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    tool_name: Optional[str] = None
```

```python
# modules/control_agent/adapters/task_client/base.py
from abc import ABC, abstractmethod
from typing import Optional
from modules.control_agent.types.task import TaskRequest, TaskHandle, TaskResult

class TaskClient(ABC):
    """提交/等待重算任务的统一端口。"""

    @abstractmethod
    async def submit(self, req: TaskRequest) -> TaskHandle:
        ...

    @abstractmethod
    async def wait(self, handle: TaskHandle, timeout_seconds: Optional[int] = None) -> TaskResult:
        ...
```

ToolExecutor 节点改造（示意）：

```python
async def tool_executor_node(state: dict, task_client: "TaskClient") -> dict:
    tool_call = state["tool_calls"][0]
    handle = await task_client.submit(TaskRequest(
        tool_name=tool_call["name"],
        args=tool_call["args"],
        timeout_seconds=300,
        trace_id=state.get("trace_id"),
        request_id=state.get("request_id"),
        step_id=state.get("step_id"),
    ))
    result = await task_client.wait(handle)
    return {"tool_results": [result]}
```

最小实现：提供 `InprocTaskClient`（线程池/子进程）作为开发态回退，生产接 Celery/Ray 等 Worker。

### 9.2 去循环：用状态机/有界 DAG 代替“Reasoner自循环”（必做）

路由策略：
- 简单查询 → ReAct 单轮（最多 1 次 tool + final）
- 复杂任务 → Planner → Executor（≤10 步）
- 高风险 → Risk → Confirm → Executor（串行闭环）

状态机（示意）：

```text
INIT -> (REACT | PLAN | RISK) -> (CONFIRM?) -> EXEC -> AGGREGATE -> (FINISH | DEGRADED | ERROR)
```

约束：为 `max_plan_steps/max_tool_calls` 设默认预算；任何分支不得回到 Reasoner 做不定长循环。

### 9.3 可观测性：指标/追踪/SSE 契约（必做）

- 指标：`agent.request.latency`, `tool.call.latency`, `memory.search.latency`, `queue.wait.seconds`, `queue.exec.seconds`, `sse.events`
- 追踪：OpenTelemetry span 链路 `controller.query → router → agent.step → task.submit → worker.exec → http.call`
- SSE 契约：统一携带 `traceId/requestId/eventId/timestamp/stepId/isFinal` 与 `files[]`；详见《appendix-01-Contracts_SSE_and_Tool_Schema.md》

示例事件：

```json
{
  "requestId": "r-001",
  "traceId": "t-abc",
  "eventId": "e-023",
  "timestamp": 1730412345123,
  "stepId": "nl2sql-1",
  "messageType": "tool_result",
  "isFinal": false,
  "toolResult": {"toolName": "nl2sql", "toolParam": {"query": "..."}, "toolOutput": {"sql": "..."}},
  "files": [{"fileName": "分析报告.html", "domainUrl": "http://..."}]
}
```

## 五、会话生命周期管理

### 5.1 会话状态机

```mermaid
stateDiagram-v2
    [*] --> Inactive: 会话创建

    Inactive --> Active: 收到请求<br/>更新last_active_at
    Active --> Active: 持续交互<br/>刷新last_active_at

    Active --> Idle: 2分钟无活动
    Idle --> Active: 收到新请求

    Idle --> Expired: 30分钟无活动
    Active --> Expired: 24小时强制过期

    Expired --> [*]: 会话归档到Memory<br/>删除session_store记录

    note right of Active
      状态：活跃
      上下文：完整保留
      滑动窗口：持续应用
    end note

    note right of Idle
      状态：静默
      上下文：保留
      资源：降级（释放部分内存）
    end note

    note right of Expired
      状态：过期
      上下文：归档摘要
      会话：可复用run_id创建新会话
    end note
```

### 5.2 会话策略

#### 5.2.1 会话类型

| 会话类型 | run_id | 生命周期 | 适用场景 |
|---------|--------|---------|---------|
| **单轮会话** | `None` | 请求结束即销毁 | 简单查询、状态获取 |
| **短期会话** | 客户端生成 | 30分钟超时 | 连续对话、设备调试 |
| **长期会话** | 客户端生成+持久化 | 24小时超时 | 复杂场景编排、学习交互 |

#### 5.2.2 会话刷新条件

```mermaid
graph LR
    REQUEST[新请求] --> CHECK_RUN{run_id存在?}

    CHECK_RUN -->|否| NEW_SESSION[创建新会话]
    CHECK_RUN -->|是| LOAD_SESSION[加载会话]

    LOAD_SESSION --> CHECK_EXPIRE{会话过期?}
    CHECK_EXPIRE -->|是| ARCHIVE[归档旧会话到Memory]
    CHECK_EXPIRE -->|否| CHECK_DOMAIN{domain切换?}

    ARCHIVE --> NEW_SESSION

    CHECK_DOMAIN -->|是| ARCHIVE
    CHECK_DOMAIN -->|否| CHECK_INTENT{刷新意图?}

    CHECK_INTENT -->|是<br/>"新对话"等关键词| ARCHIVE
    CHECK_INTENT -->|否| REUSE_SESSION[复用会话]

    NEW_SESSION --> START[开始处理]
    REUSE_SESSION --> START

    style ARCHIVE fill:#FF9800
    style REUSE_SESSION fill:#4CAF50
```

**刷新触发条件**：
1. **显式刷新**：用户说"新对话"、"重新开始"、"forget"等关键词
2. **隐式刷新**：
   - 会话过期（30分钟无活动或24小时绝对超时）
   - 切换memory_domain（如从"home"切到"work"）
3. **归档策略**：
   - 旧会话生成摘要（关键事实+执行统计）
   - 写入Memory作为语义记忆
   - 删除session_store记录（释放存储）

## 六、核心接口契约

### 6.1 AgentState（状态流转）

```python
class AgentState(TypedDict):
    """在LangGraph节点间流转的状态"""
    # 请求与会话
    request: ControlRequest
    session_id: str
    run_id: Optional[str]

    # 上下文
    memory_context: Optional[Dict[str, Any]]
    llm_context: Optional[Dict[str, Any]]
    conversation_history: List[Dict[str, str]]

    # 推理过程
    reasoning: Optional[str]
    next_action: Literal["tool_call", "delegate", "confirm", "respond"]

    # 工具调用
    tool_calls: Optional[List[Dict[str, Any]]]
    tool_results: Optional[List[Dict[str, Any]]]

    # 子Agent委托（多Agent模式）
    subtasks: Optional[List[SubAgentTask]]
    subtask_results: Optional[List[SubAgentResult]]

    # 确认流程
    confirmation_request: Optional[ConfirmationRequest]
    confirmation_response: Optional[ConfirmationResponse]

    # 最终输出
    response_text: Optional[str]
    actions_executed: List[ActionResult]

    # 控制
    iteration_count: int
    max_iterations: int = 10
```

### 6.2 NodeInput/NodeOutput（节点契约）

```python
# 所有节点遵循统一输入输出
NodeInput = AgentState
NodeOutput = AgentState

# 节点函数签名
async def node_function(state: NodeInput) -> NodeOutput:
    """
    所有节点必须：
    1. 接收 AgentState
    2. 修改状态（在职责范围内）
    3. 返回更新后的 AgentState
    """
    pass
```

### 6.3 SubAgentTask（子任务定义）

```python
class SubAgentTask(BaseModel):
    """子Agent任务"""
    task_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    agent_type: str  # "planner", "risk", "device", "memory", "scene"

    input_data: Dict[str, Any]
    depends_on: List[str] = []  # 依赖的其他task_id

    timeout_seconds: int = 30
    priority: int = 5

    # 执行状态
    status: Literal["pending", "running", "success", "failed"] = "pending"
    result: Optional[Dict[str, Any]] = None
    error: Optional[ErrorInfo] = None

    # 时间戳
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
```

---

## 七、最佳实践

### 7.1 何时使用多Agent模式

```mermaid
graph LR
    TASK[任务特征] --> Q1{需要专业知识?}
    Q1 -->|是| Q2{可拆解为独立子任务?}
    Q1 -->|否| SINGLE[单Agent模式]

    Q2 -->|是| Q3{子任务可并行?}
    Q2 -->|否| SINGLE

    Q3 -->|是| MULTI_PAR[多Agent并行模式]
    Q3 -->|否| MULTI_SEQ[多Agent串行模式]

    style MULTI_PAR fill:#4CAF50
    style MULTI_SEQ fill:#FF9800
    style SINGLE fill:#2196F3
```

**推荐场景**：

| 场景 | 模式选择 | 理由 |
|-----|---------|------|
| "开灯" | 单Agent | 简单直接，无需拆解 |
| "回家模式（开灯+开空调+播放音乐）" | SceneAgent + 并行DeviceAgent | 可并行执行，提高效率 |
| "规划明天的早晨唤醒流程" | PlannerAgent → RiskAgent → 串行DeviceAgent | 有依赖关系，需串行 |
| "解锁门" | RiskAgent + ConfirmationGate + DeviceAgent | 高风险，需评估+确认 |

### 7.2 上下文窗口优化

**策略清单**：

1. ✅ **优先压缩Memory上下文**（通过LLM摘要）而不是丢弃对话历史
2. ✅ **重要消息标记**：用户确认、错误、关键决策标记 `importance=1.0`
3. ✅ **避免重复检索**：同一会话内，相同查询结果缓存5分钟
4. ✅ **分层存储**：
   - 短期（对话历史）：session_store（内存/Redis）
   - 长期（情节记忆）：Memory（Qdrant+Neo4j）
5. ⚠️ **Token预算告警**：当使用率 > 90%时，主动触发摘要压缩

### 7.3 多Agent协作陷阱

**常见问题与解决方案**：

| 问题 | 表现 | 解决方案 |
|-----|------|---------|
| **循环依赖** | 子Agent A等待B，B等待A | 设计时强制DAG，检测循环并报错 |
| **超时雪崩** | 一个子Agent超时导致整体超时 | 设置合理的单个子Agent超时（< 总超时/子Agent数） |
| **状态不一致** | 并行子Agent修改同一设备状态 | 引入锁机制或串行化冲突子任务 |
| **结果丢失** | 聚合器未正确收集所有结果 | 使用 `asyncio.gather` 确保所有子任务完成 |
| **错误传播** | 一个子Agent失败，不知如何处理 | 定义失败策略（重试/降级/整体失败） |

---

## 八、运行示例

### 示例 1：单Agent模式（简单查询）

```mermaid
sequenceDiagram
    participant User as 用户
    participant Main as Control Agent
    participant Ret as Retriever
    participant LLM as Reasoner(LLM)

    User->>Main: "客厅温度多少？"
    Main->>Ret: 检索相关记忆
    Ret-->>Main: memory_context
    Main->>LLM: 构建Prompt + 推理
    LLM-->>Main: response_text="当前客厅温度22°C"
    Main-->>User: "当前客厅温度22°C"

    Note over Main,LLM: 无需工具调用，直接响应<br/>总耗时 < 1s
```

### 示例 2：工具调用模式（设备控制）

```mermaid
sequenceDiagram
    participant User as 用户
    participant Main as Control Agent
    participant LLM as Reasoner(LLM)
    participant Tool as ToolExecutor
    participant Device as CAL Gateway

    User->>Main: "把客厅灯调亮一些"
    Main->>LLM: 推理
    LLM-->>Main: tool_call: device.execute(target="light.living_room", brightness=90)
    Main->>Tool: 执行工具
    Tool->>Device: execute(action)
    Device-->>Tool: success
    Tool-->>Main: tool_result
    Main->>LLM: 基于结果推理
    LLM-->>Main: response_text="已将客厅灯亮度调至90%"
    Main-->>User: "已将客厅灯亮度调至90%"

    Note over Main,Device: 工具调用模式<br/>总耗时 1-3s
```

### 示例 3：多Agent协作模式（复杂场景）

```mermaid
sequenceDiagram
    participant User as 用户
    participant Main as Control Agent
    participant Router as 任务路由器
    participant Planner as PlannerAgent
    participant Risk as RiskAgent
    participant Device as DeviceAgent
    participant Agg as 结果聚合器

    User->>Main: "晚安，帮我准备睡觉"
    Main->>Router: 复杂任务分析

    par 并行子任务
        Router->>Planner: 生成睡眠场景计划
        Router->>Risk: 评估安全风险
    end

    Planner-->>Agg: ExecutionPlan(关灯、锁门、开空调)
    Risk-->>Agg: RiskAssessment(需确认：锁门)

    Agg->>Main: 聚合结果
    Main->>User: 确认请求："即将锁门，是否继续？"
    User->>Main: "确认"

    Main->>Device: 批量执行(关灯、开空调)
    Main->>Device: 执行(锁门)

    Device-->>Main: 全部成功
    Main-->>User: "晚安，已为您准备好睡眠环境"

    Note over Main,Device: 多Agent协作<br/>总耗时 3-10s
```

---

## 下一步阅读

- [05-LLM_Provider.md](./05-LLM_Provider.md) - LLM Provider 集成详解（Prompt 模板、Tool Schema、错误处理）
- [06-Multi_Agent_Deep_Dive.md](./06-Multi_Agent_Deep_Dive.md) - 多Agent架构深入剖析（实现细节、性能优化）
- [07-Testing_Strategy.md](./07-Testing_Strategy.md) - Agent测试策略（单元测试、集成测试、端到端测试）
