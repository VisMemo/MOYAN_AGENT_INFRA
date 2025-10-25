# Control Agent 统一架构设计（Unified Architecture）
> Archived (moved from docs/ on 2025-10-03)

> **版本**：3.0 Multi-Domain Edition
> **目标**：构建业界领先的、可扩展的、通用多领域智能控制中枢
> **对齐**：MOYAN 视觉长期记忆AI中枢战略架构
> **借鉴**：OpenAI Codex + ByteDance UI-TARS 最佳实践
> **最后更新**：2025-10-01（Day 6-7集成测试完成）

---

## 零、战略定位与愿景

### 战略对齐

Control Agent 是 MOYAN 物理世界智能系统的**决策与执行大脑**，在三Agent协作体系中扮演被动响应与主动确认的核心角色：

```mermaid
graph TB
    subgraph "三Agent协作体系"
        USER[用户] -->|直接请求| CTRL
        OBS[Observer Agent<br/>主动监控] -->|提案事件| CTRL
        MEM[Memorization Agent<br/>主动记忆] -->|记忆事件| CTRL
        CTRL[Control Agent<br/>决策执行中枢]
    end

    subgraph "执行层"
        CTRL -->|统一动作| CAL[CAL Gateway]
        CAL --> DEVICES[物理设备]
    end

    subgraph "记忆层"
        CTRL <-->|检索/写入| MEMORY[Memory<br/>Qdrant+Neo4j]
    end

    style CTRL fill:#4CAF50,stroke:#2E7D32,stroke-width:3px
```

### 核心价值主张

1. **通用多领域**：插件化架构支持家居/办公/健康等任意领域扩展
2. **配置驱动智能**：Prompt管理层实现领域知识外置化，无需改代码即可新增领域
3. **永不失忆**：自动上下文压缩 + L0-L3分层记忆，支持50+轮长对话
4. **安全可靠**：Docker沙箱隔离 + 多级风险评估 + 确认机制
5. **多专家协作**：DomainPlugin架构，领域间独立扩展
6. **实时可观测**：SSE事件流 + 进度可视化 + 完整追踪
7. **智能进化**：执行结果自动回写记忆，越用越懂用户

### WOW时刻场景

| 场景 | 传统Agent | MOYAN Control Agent | 用户感受 |
|------|----------|---------------------|---------|
| **多领域无缝切换** | 需要多个专用Agent | 单一Agent支持家居/办公/健康等 | "一个助手搞定所有场景！" |
| **长对话记忆** | 10轮后失忆 | 50+轮仍记得首轮细节 | "它居然还记得我一个月前说的话！" |
| **代码执行安全** | 直接exec()风险 | Docker沙箱完全隔离 | "我可以放心让它执行任何代码！" |
| **复杂场景编排** | 单Agent处理混乱 | 多领域插件并行协作 | "一次请求就把三件事都做完了！" |
| **实时进度反馈** | 等待30秒不知道在干什么 | 实时SSE显示每一步 | "能看到它在一步步工作，太放心了！" |

---

## 一、架构总览

### 1.1 分层架构（基于六边形+CQRS）

```mermaid
graph TB
    subgraph "入站层 Inbound Adapters"
        HTTP[HTTP API<br/>FastAPI]
        WS[WebSocket<br/>SSE Stream]
        EVENT[Event Subscriber<br/>Observer提案]
    end

    subgraph "应用层 Application Layer"
        ROUTER[请求路由器<br/>复杂度分类]

        subgraph "编排引擎 Orchestration Engine"
            FSM[状态机引擎<br/>有界DAG]
            EXEC[执行编排器<br/>并发+重试]
            STREAM[事件流管理<br/>SSE Publisher]
        end

        subgraph "上下文引擎 Context Engine"
            COMPRESS[上下文压缩器<br/>Codex风格]
            LAYERED[分层记忆管理<br/>L0-L3 UI-TARS]
            WINDOW[多模态滑窗<br/>图片/音频优化]
        end

        subgraph "多Agent引擎 Multi-Agent Engine"
            COMPOSER[ComposableAgent<br/>插件化架构]
            PLANNER[PlannerAgent<br/>计划生成]
            RISK[RiskAgent<br/>风险评估]
            DEVICE[DeviceAgent<br/>设备控制]
            SCENE[SceneAgent<br/>场景编排]
        end
    end

    subgraph "领域层 Domain Layer"
        INTENT[意图理解<br/>槽位提取]
        PLAN_GEN[计划生成<br/>DAG构建]
        RISK_EVAL[风险评估<br/>多因素打分]
        CONFIRM[确认策略<br/>摘要生成]
    end

    subgraph "端口层 Ports"
        MEM_PORT[MemoryPort<br/>search/write/update]
        DEV_PORT[DevicePort<br/>execute/status]
        TASK_PORT[TaskPort<br/>重算任务队列]
        BUS_PORT[EventBusPort<br/>publish/subscribe]
    end

    subgraph "出站层 Outbound Adapters"
        MEM[Memory Service<br/>Qdrant+Neo4j]
        CAL[CAL Gateway<br/>MCP Server]
        WORKER[Task Workers<br/>Celery/NATS]
        SANDBOX[Docker Sandbox<br/>隔离执行]
    end

    HTTP --> ROUTER
    WS --> STREAM
    EVENT --> ROUTER

    ROUTER --> FSM
    FSM --> EXEC
    FSM --> COMPRESS
    FSM --> COMPOSER

    COMPRESS --> LAYERED
    LAYERED --> WINDOW

    COMPOSER --> PLANNER
    COMPOSER --> RISK
    COMPOSER --> DEVICE
    COMPOSER --> SCENE

    PLANNER --> INTENT
    PLANNER --> PLAN_GEN
    RISK --> RISK_EVAL
    DEVICE --> CONFIRM

    FSM --> MEM_PORT
    EXEC --> DEV_PORT
    EXEC --> TASK_PORT
    STREAM --> BUS_PORT

    MEM_PORT --> MEM
    DEV_PORT --> CAL
    TASK_PORT --> WORKER
    TASK_PORT --> SANDBOX

    style ROUTER fill:#FF9800
    style COMPRESS fill:#2196F3
    style COMPOSER fill:#9C27B0
    style SANDBOX fill:#f44336
```

### 1.3 P0 安全栓（融合 08-Full_Design）

- 进程隔离（TaskClient→Worker）：所有重算类工具（视频/NL2SQL/CodeInterpreter）由编排层通过 TaskClient 提交到独立 Worker 进程池，隔离崩溃与阻塞、支持水平扩展。
- 去循环（状态机/有界 DAG）：路由到有界分支（React/Plan/Risk→Confirm），设定 `max_plan_steps=10`、`max_tool_calls=3`、`tool_timeout=300s`，避免 Reasoner 自循环导致状态膨胀与调试困难。
- 可观测（一次到位）：SSE 事件统一契约（`requestId/traceId/eventId/timestamp/stepId/run_id/user_id/memory_domain/isFinal`），Prom/OTel 全链路埋点。

实现参考：`modules/control_agent/types/task.py`, `modules/control_agent/adapters/task_client/base.py`, `modules/control_agent/adapters/task_client/inproc.py`。

```mermaid
flowchart TB
  Reasoner --> ToolExec[ToolExecutor(薄)]
  ToolExec --> Submit[TaskClient.submit]
  Submit --> Q[(Queue)]
  Q --> W1[Video Worker]
  Q --> W2[NL2SQL Worker]
  Q --> W3[CodeInterpreter Worker]
  W1 --> Q
  W2 --> Q
  W3 --> Q
  Q --> Wait[TaskClient.wait]
  Wait --> Orchestrator
  style ToolExec fill:#4CAF50
```

```mermaid
stateDiagram-v2
  [*]-->INIT
  INIT-->REACT: 简单
  INIT-->PLAN: 复杂
  INIT-->RISK: 高风险
  RISK-->CONFIRM
  CONFIRM-->EXEC: 同意
  CONFIRM-->DONE: 拒绝
  PLAN-->EXEC
  REACT-->EXEC: 需工具
  REACT-->DONE: 直接回答
  EXEC-->AGG
  AGG-->DONE
  note right of EXEC: max_tool_calls=3 / timeout=300s
  note right of PLAN: max_plan_steps=10
```

### 1.4 缓存与成本控制（融合 08-Full_Design）

- Prompt 缓存：请求携带 `prompt_cache_key`，利用模型侧缓存计入 `cached_input_tokens`；建设成本仪表盘。
- 摘要缓存：内置摘要写回（MemoryPort），检索优先命中摘要条目，显著降低上下文 token。
- 工具/配置 memo：模型列表、CAL/MCP 工具描述 memoize；昂贵工具结果按 `run_id+参数哈希` 短期缓存。
- SSE 批量/节流：减少网络与前端渲染开销。

```mermaid
flowchart TB
  PB[PromptBuilder] --> CacheKey[prompt_cache_key]
  CacheKey --> LLMAPI
  LLMAPI --> Cached[cached_input_tokens]
  Cached --> Metrics
  MemoryPort --> SummaryCache
  SummaryCache --> PB
  ToolCfg[工具/模型配置] --> Memo[memoize]
  Memo --> TaskClient
  TaskClient --> ResultCache[run_id + args hash]
  ResultCache --> TaskClient
  SSE --> Batch[批量/节流]
  Batch --> UI
  style SummaryCache fill:#FFCC80
```

### 1.5 与 MemoryPort 三键对齐与作用域回退

- 三键：`user_id(list[str])`、`memory_domain(str)`、`run_id(str)` 为隔离/域内优先/会话打包的核心键位，不再使用 `agent_id` 隔离。
- 检索作用域：默认 `domain`；按配置回退 `session → domain → user`；支持 `user_match=any|all`。
- 图邻域限制：默认 `user_id ∧ memory_domain` 内展开；可显式放开跨域/跨用户（诊断/审计）。


### 1.2 核心模块清单

| 模块 | 职责 | 借鉴来源 | 状态 |
|-----|------|---------|------|
| **上下文压缩器** | Token使用率>80%触发自动压缩 | Codex | ✅ P0必做 |
| **分层记忆管理** | L0永久/L1会话/L2循环/L3瞬时 | UI-TARS | ✅ P0必做 |
| **多模态滑窗** | 图片/音频差异化保留策略 | UI-TARS | ✅ P1重要 |
| **ComposableAgent** | 插件化多Agent协作引擎 | UI-TARS | ✅ P1重要 |
| **Docker沙箱** | 代码执行隔离（CPU/内存/网络限制）| Codex | ✅ P0必做 |
| **事件流架构** | SSE实时进度推送 | Tarko | ✅ P0必做 |
| **任务队列隔离** | 重算工具进程隔离 | 原创 | ✅ P0必做 |
| **状态机引擎** | 有界DAG（防循环） | 原创 | ✅ P0必做 |

---

## 一点五、V3.0 重大架构变更（多领域与配置驱动）

> **版本演进**：V2.0（家居专用）→ V3.0（通用多领域）
> **完成时间**：Day 1-7实现，Day 8文档更新
> **测试覆盖**：64个测试全部通过（从10个增长至64个，+540%）

### 1.5.1 核心变更概览

**变更1：Prompt管理层的引入**

**战略目标**：实现领域知识与代码解耦，支持配置驱动的多领域扩展。

**实现方案**：
```
prompts/
├── registry.py                    # PromptRegistry核心加载器
└── templates/
    ├── base/                      # 通用Prompt（领域无关）
    │   ├── system.yaml            # 通用系统提示
    │   └── reasoning.yaml         # ReAct推理框架
    └── domains/                   # 领域Prompt（可插拔）
        ├── home/intent.yaml       # 家居意图识别（实体/风险规则）
        ├── office/intent.yaml     # 办公意图识别
        └── health/intent.yaml     # 健康意图识别
```

**核心能力**：
- `get_entities(domain, entity_type)`: 提取领域实体列表（rooms/devices/actions）
- `get_risk_patterns(domain)`: 提取风险评估规则
- `render(key, **kwargs)`: 渲染Prompt模板
- 单例模式全局访问：`get_registry()`

**影响范围**：
- Domain层（intent/planner/risk）从硬编码改为从PromptRegistry读取
- 新增领域只需添加YAML文件，无需改动Python代码
- 测试覆盖：18个Prompt管理层单元测试

**变更2：Domain层配置驱动化**

**战略目标**：消除硬编码的房间/设备/动作列表，实现domain参数通用化。

**实现方案**：
- 所有domain层函数新增`domain: str = "home"`参数（默认值保证向后兼容）
- 从`registry.get_entities(domain, ...)`动态获取实体
- Intent格式标准化：`{action_type}_{device_id}`（如`turn_on_light`）

**关键修复**：
- Bug修复：`intent.split("_", 1)` → `rsplit("_", 1)`（修复解析错误）

**测试覆盖**：
- 15个多领域测试（home/office/health）
- 跨领域隔离性验证（确保领域间实体不混淆）

**变更3：ComposableAgent插件化架构**

**战略目标**：从家居专用Agent升级为通用多领域智能体。

**实现方案**：
```python
# 旧架构（V2.0）- 硬编码家居领域
class AgentPlugin(ABC):
    def get_tools(self) -> List[Dict]: ...
    def on_tool_call(self, tool_name, args): ...

# 新架构（V3.0）- DomainPlugin + 三层选择策略
class DomainPlugin(ABC):
    @property
    def domain(self) -> str: ...                      # 领域标识（home/office/health）
    def can_handle(self, intent: str) -> bool: ...    # 基于intent自动识别
    async def pre_process(self, session, ctx): ...    # 预处理钩子（注入risk_policy）
    async def post_process(self, result, session): ... # 后处理钩子

class ComposableAgent:
    def select_plugin(self, intent, explicit_domain):
        # 三层选择策略：
        # 1. 显式domain参数优先（agent_domain="office"）
        # 2. 基于intent自动选择（调用can_handle()）
        # 3. 默认domain兜底（default_domain="home"）
        ...
```

**实现示例**：
- `HomeDomainPlugin`: 支持6个房间类型、8个设备类型、7个常见动作
- `OfficeDomainPlugin`: 支持5个空间类型、6个设备类型、8个任务动作
- `HealthDomainPlugin`: （预留，已有YAML模板）

**测试覆盖**：
- 12个ComposableAgent单元测试（插件注册、选择、端到端）
- 9个集成测试（多领域切换、确认流程、边界保护）

### 1.5.2 架构影响分析

**新增能力**：
1. **多领域运行**：同一套代码支持home/office/health切换
2. **配置热重载**：开发环境可`registry.reload()`动态加载YAML
3. **领域隔离**：测试验证跨领域实体不混淆
4. **动态路由**：基于intent自动选择领域，无需用户显式指定

**文件变更统计**：
- Day 1-2: +9文件（Prompt管理层）
- Day 3-4: 修改4文件（domain层） + 新增15测试
- Day 5: +5文件（DomainPlugin架构） + 新增12测试
- Day 6-7: +1文件（集成测试） + 修复1文件（边界bug）
- 累计测试：10 → 64（+540%）

**向后兼容性**：
- ✅ 所有domain参数默认`"home"`，旧调用不受影响
- ✅ ComposableAgent为可选上层，state_machine仍可独立使用
- ✅ 端口稳定：未改动MemoryPort/DevicePort等公共API

### 1.5.3 V2.0 → V3.0 迁移指南

**开发者无需迁移**（零破坏性）：
- 所有现有调用保持不变（默认domain="home"）
- 新增领域能力为增量扩展，不影响现有功能

**如需使用多领域能力**：
1. 初始化ComposableAgent时注册多个插件：
   ```python
   plugins = [HomeDomainPlugin(), OfficeDomainPlugin()]
   agent = ComposableAgent(plugins=plugins, default_domain="home")
   await agent.initialize()
   ```

2. 请求时指定领域（可选）：
   ```python
   result = await agent.handle(
       intent_text="打开会议室投影仪",
       agent_domain="office"  # 显式指定；或留空让can_handle自动识别
   )
   ```

3. 新增自定义领域：
   - 添加`prompts/templates/domains/{domain}/intent.yaml`
   - 定义entities（rooms/devices/actions）和risk_patterns
   - 实现`{Domain}Plugin`继承`DomainPlugin`
   - 注册到ComposableAgent即可

---

## 二、核心组件详解（V3.0更新）

### 2.0 Prompt管理系统（V3.0新增）

**设计思想**：领域知识外置化，支持配置驱动的多领域扩展。

#### 2.0.1 PromptRegistry核心加载器

**文件**：`prompts/registry.py`（266行）

**核心功能**：
```python
class PromptRegistry:
    """Prompt管理注册表（单例模式）"""

    def get(self, key: str) -> PromptTemplate:
        """获取Prompt模板（如 "home.intent"）"""

    def render(self, key: str, **kwargs) -> str:
        """渲染模板（填充变量）"""

    def get_entities(self, domain: str, entity_type: str) -> List[Dict]:
        """提取领域实体（rooms/devices/actions）"""

    def get_risk_patterns(self, domain: str) -> Dict:
        """提取风险评估规则"""

    def list_prompts(self, domain: Optional[str] = None) -> List[str]:
        """列出所有已加载Prompt"""
```

**YAML模板示例**（`prompts/templates/domains/home/intent.yaml`）：
```yaml
version: "1.0"
domain: "home"
name: "家居意图识别"

entities:
  rooms:
    - name: "客厅"
      id: "living_room"
      aliases: ["大厅"]

  devices:
    - name: "灯"
      id: "light"
      actions: ["turn_on", "turn_off"]
      risk_level: "low"

  actions:
    - keywords: ["打开", "开"]
      intent: "turn_on"

risk_patterns:
  high_risk_devices: "lock|door|alarm"
  confirmation_required:
    - device: "lock"
      reason: "安防设备需确认"
```

**集成到Domain层**：
```python
# domain/intent.py（配置驱动重写后）
from ..prompts import get_registry

def extract(intent_text: str, memory_slice: Dict, history: List, domain: str = "home"):
    registry = get_registry()

    # 从YAML动态获取实体
    rooms = registry.get_entities(domain, "rooms")
    devices = registry.get_entities(domain, "devices")
    actions = registry.get_entities(domain, "actions")

    # 基于配置进行匹配...
```

**领域覆盖**：
- **home**：6个房间类型、8个设备类型、7个常见动作、4个场景模式
- **office**：5个空间类型、6个设备类型、8个任务动作、会议预定规则
- **health**：7个健康指标、5个测量设备、6个任务类型、异常值检测规则

---

## 二、核心组件详解

### 2.1 上下文工程系统（Context Engineering）

#### 2.1.1 自动压缩器（Auto Compressor）

**设计思想**：借鉴Codex的`auto_compact_token_limit`机制，当Token使用率达到阈值时自动触发压缩。

```python
# modules/control_agent/application/context/compressor.py
from dataclasses import dataclass
from typing import List, Dict, Any, Optional

@dataclass
class CompactionConfig:
    """压缩配置"""
    auto_compact_threshold: float = 0.8  # Token使用率阈值
    context_window: int = 128000  # 模型上下文窗口
    max_user_message_tokens: int = 2000  # 用户消息最大保留
    summarization_model: str = "gpt-4o-mini"  # 摘要模型
    summary_max_tokens: int = 500

class ConversationCompressor:
    """对话压缩器 - 基于Codex设计"""

    def __init__(self, config: CompactionConfig, memory_port: "MemoryPort"):
        self.config = config
        self.memory_port = memory_port
        self.total_tokens = 0

    async def should_compact(self) -> bool:
        """判断是否需要压缩"""
        usage_ratio = self.total_tokens / self.config.context_window
        return usage_ratio >= self.config.auto_compact_threshold

    async def compress_conversation(
        self,
        messages: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """
        执行压缩流程

        Returns:
            压缩后的消息列表（系统提示 + 摘要 + 最近5条）
        """
        # Step 1: 收集用户消息
        user_messages = [msg for msg in messages if msg["role"] == "user"]
        user_text = "\n".join([m["content"] for m in user_messages])

        # Step 2: 截断过长内容（保留头尾）
        if len(user_text) > self.config.max_user_message_tokens * 4:
            user_text = self._truncate_middle(user_text, self.config.max_user_message_tokens * 4)

        # Step 3: 调用LLM生成摘要
        summary = await self._generate_summary(user_text)

        # Step 4: 构建压缩后的历史
        compacted = [
            messages[0],  # 系统提示
            {
                "role": "user",
                "content": f"""[历史对话摘要]
用户之前的请求：
{user_text[:500]}...

对话摘要：
{summary}

[当前对话继续]"""
            }
        ] + messages[-5:]  # 保留最近5条原始消息

        # Step 5: 写入永久记忆（完整历史）
        await self.memory_port.write([
            MemoryEntry(
                kind="episodic",
                modality="text",
                content={
                    "summary": summary,
                    "compressed_at": datetime.now(timezone.utc).isoformat(),
                    "original_length": len(messages),
                    "user_messages": user_messages
                },
                metadata={
                    "user_id": ["current_user"],
                    "memory_domain": "conversation",
                    "run_id": "current_session",
                    "importance": 0.7
                }
            )
        ])

        return compacted

    async def _generate_summary(self, text: str) -> str:
        """生成摘要（调用LLM）"""
        prompt = f"""请将以下对话内容总结为简洁的摘要，保留关键信息：

对话内容：
{text}

摘要要求：
1. 保留用户的核心意图和需求
2. 保留重要的实体（人名、地点、设备名称）
3. 保留关键决策和执行结果
4. 最多 500 字

摘要："""

        response = await self.llm_client.complete(
            model=self.config.summarization_model,
            messages=[{"role": "user", "content": prompt}],
            max_tokens=self.config.summary_max_tokens
        )
        return response.content

    def _truncate_middle(self, text: str, max_bytes: int) -> str:
        """中间截断（保留头尾）- Codex风格"""
        if len(text.encode()) <= max_bytes:
            return text

        half = max_bytes // 2
        head = text[:half].encode()[:half].decode(errors='ignore')
        tail = text[-half:].encode()[-half:].decode(errors='ignore')
        return f"{head}\n...[省略 {len(text)-len(head)-len(tail)} 字符]...\n{tail}"
```

**集成到状态机**：

```python
# 在Reasoner节点中集成
async def reasoner_node(state: dict) -> dict:
    """推理节点 - 自动触发压缩"""
    compressor = state["compressor"]

    # 检查Token使用率
    if await compressor.should_compact():
        state["messages"] = await compressor.compress_conversation(state["messages"])
        state["_compacted"] = True
        state["_compact_count"] = state.get("_compact_count", 0) + 1

    # 正常推理
    response = await llm_client.chat(
        messages=state["messages"],
        tools=state["tools"]
    )

    return {"messages": state["messages"] + [response]}
```

#### 2.1.2 分层记忆管理（Layered Memory - L0-L3）

**设计思想**：借鉴UI-TARS的多层记忆模型，按生命周期分层管理上下文。

```python
# modules/control_agent/application/context/layered_memory.py
from enum import Enum
from datetime import datetime, timedelta
from typing import Any, Optional, List, Dict

class MemoryLayer(Enum):
    """记忆层级 - UI-TARS风格"""
    L0_PERMANENT = 0   # 永久层：用户初始输入、最终答案、关键决策
    L1_RUN = 1         # 会话层：当前会话的Plan、子任务结果
    L2_LOOP = 2        # 循环层：Tool Call、Tool Result、中间状态
    L3_EPHEMERAL = 3   # 瞬时层：流式chunk、进度更新

@dataclass
class LayeredMemoryEntry:
    """分层记忆条目"""
    layer: MemoryLayer
    content: Any
    timestamp: datetime
    ttl: Optional[int] = None  # 生存时间（秒）
    importance: float = 0.5  # 重要性评分（0-1）

class LayeredMemoryManager:
    """分层记忆管理器"""

    def __init__(self):
        self.memories = {
            MemoryLayer.L0_PERMANENT: [],
            MemoryLayer.L1_RUN: [],
            MemoryLayer.L2_LOOP: [],
            MemoryLayer.L3_EPHEMERAL: []
        }

    async def add(
        self,
        layer: MemoryLayer,
        content: Any,
        ttl: Optional[int] = None,
        importance: float = 0.5
    ):
        """添加记忆条目"""
        entry = LayeredMemoryEntry(
            layer=layer,
            content=content,
            timestamp=datetime.now(timezone.utc),
            ttl=ttl,
            importance=importance
        )
        self.memories[layer].append(entry)

    async def cleanup_layer(self, layer: MemoryLayer):
        """清理指定层（Loop/Ephemeral结束时调用）"""
        if layer in [MemoryLayer.L2_LOOP, MemoryLayer.L3_EPHEMERAL]:
            self.memories[layer] = []

    async def build_context(
        self,
        max_tokens: int,
        include_layers: List[MemoryLayer] = None
    ) -> List[Dict]:
        """
        构建上下文（优先级：L0 > L1 > L2 > L3）

        Args:
            max_tokens: Token预算
            include_layers: 包含的层级（默认全部）

        Returns:
            按优先级排序的上下文列表
        """
        if include_layers is None:
            include_layers = list(MemoryLayer)

        context = []
        remaining_tokens = max_tokens

        # 按层级优先级处理
        for layer in sorted(include_layers, key=lambda x: x.value):
            layer_entries = []

            for entry in self.memories[layer]:
                # 检查TTL是否过期
                if entry.ttl:
                    elapsed = (datetime.now(timezone.utc) - entry.timestamp).seconds
                    if elapsed > entry.ttl:
                        continue  # 跳过过期条目

                # 估算Token消耗
                entry_tokens = self._estimate_tokens(entry.content)

                if entry_tokens <= remaining_tokens:
                    layer_entries.append({
                        "layer": layer.name,
                        "content": entry.content,
                        "importance": entry.importance,
                        "timestamp": entry.timestamp.isoformat()
                    })
                    remaining_tokens -= entry_tokens
                else:
                    # Token不足，停止当前层
                    break

            # 按重要性排序（重要的靠前）
            layer_entries.sort(key=lambda x: x["importance"], reverse=True)
            context.extend(layer_entries)

        return context

    def _estimate_tokens(self, content: Any) -> int:
        """估算Token消耗（1 token ≈ 4 bytes）"""
        return len(str(content)) // 4
```

**使用示例**：

```python
# 在Control Agent中使用
memory_mgr = LayeredMemoryManager()

# L0: 用户初始请求（永久保留）
await memory_mgr.add(
    MemoryLayer.L0_PERMANENT,
    {"user_intent": "帮我分析客厅的使用习惯", "timestamp": "2025-01-15T10:00:00"},
    importance=1.0
)

# L1: 生成的Plan（当前会话）
await memory_mgr.add(
    MemoryLayer.L1_RUN,
    {"plan": {"steps": ["检索历史", "分析模式", "生成报告"], "status": "in_progress"}},
    importance=0.8
)

# L2: Tool调用结果（当前循环，5分钟后过期）
await memory_mgr.add(
    MemoryLayer.L2_LOOP,
    {"tool": "memory.search", "result": {"hits": 50}},
    ttl=300,
    importance=0.6
)

# L3: 流式输出chunk（临时，10秒后过期）
await memory_mgr.add(
    MemoryLayer.L3_EPHEMERAL,
    {"chunk": "正在分析...", "progress": 0.3},
    ttl=10,
    importance=0.3
)

# 构建上下文（限制8000 tokens）
context = await memory_mgr.build_context(max_tokens=8000)
```

#### 2.1.3 多模态滑动窗口（Multimodal Sliding Window）

**设计思想**：借鉴UI-TARS的模态差异化处理策略，图片/音频采用占位符+描述。

```python
# modules/control_agent/application/context/multimodal_window.py
class MultimodalSlidingWindow:
    """多模态滑动窗口 - UI-TARS风格"""

    def __init__(
        self,
        max_images: int = 3,
        max_audio: int = 2,
        max_text_messages: int = 20,
        max_tool_results: int = 10
    ):
        self.max_images = max_images
        self.max_audio = max_audio
        self.max_text_messages = max_text_messages
        self.max_tool_results = max_tool_results

    async def apply_window(
        self,
        messages: List[Dict[str, Any]]
    ) -> List[Dict[str, Any]]:
        """应用滑动窗口策略"""

        # Step 1: 分类消息
        categorized = self._categorize_messages(messages)

        # Step 2: 对每种模态应用不同策略
        pruned = []

        # 文本消息：保留最近N条 + 重要的
        text_msgs = self._prune_text_messages(
            categorized["text"],
            self.max_text_messages
        )
        pruned.extend(text_msgs)

        # 图片消息：保留最近N张，旧图替换为描述
        image_msgs = await self._prune_image_messages(
            categorized["images"],
            self.max_images
        )
        pruned.extend(image_msgs)

        # 音频消息：保留最近N段，旧音频替换为ASR文本
        audio_msgs = await self._prune_audio_messages(
            categorized["audio"],
            self.max_audio
        )
        pruned.extend(audio_msgs)

        # Tool结果：保留最近N个
        tool_msgs = self._prune_tool_results(
            categorized["tool_results"],
            self.max_tool_results
        )
        pruned.extend(tool_msgs)

        # Step 3: 按时间排序
        pruned.sort(key=lambda m: m.get("timestamp", 0))

        return pruned

    async def _prune_image_messages(
        self,
        messages: List[Dict],
        max_count: int
    ) -> List[Dict]:
        """
        保留最近的图片，旧图片替换为占位符

        策略：
        1. 保留最近max_count张图片的完整base64
        2. 旧图片通过Vision模型生成描述
        3. 替换为文本占位符
        """
        if len(messages) <= max_count:
            return messages

        # 保留最近的图片
        recent = messages[-max_count:]

        # 旧图片替换为描述
        old = messages[:-max_count]
        for msg in old:
            if isinstance(msg["content"], list):
                for item in msg["content"]:
                    if item.get("type") == "image_url":
                        # 调用Vision模型生成描述
                        description = await self._describe_image(
                            item["image_url"]["url"]
                        )
                        # 替换为文本占位符
                        item["type"] = "text"
                        item["text"] = f"[图片占位符: {description}]"
                        del item["image_url"]

        return old + recent

    async def _describe_image(self, image_url: str) -> str:
        """生成图片描述（用于占位符）"""
        response = await vision_client.complete(
            messages=[{
                "role": "user",
                "content": [
                    {"type": "image_url", "image_url": {"url": image_url}},
                    {"type": "text", "text": "用一句话描述这张图片的关键内容"}
                ]
            }],
            max_tokens=50
        )
        return response.content
```

---

### 2.2 多Agent协作引擎（Multi-Agent Engine - V3.0重构）

#### 2.2.1 DomainPlugin架构（核心）

**设计思想**：从V2.0的`AgentPlugin`（工具驱动）升级为`DomainPlugin`（领域驱动），支持通用多领域智能体。

**文件**：`application/multi_agent/domain_plugin.py`（69行）

```python
# modules/control_agent/application/multi_agent/domain_plugin.py
from abc import ABC, abstractmethod
from typing import Dict, Any

class DomainPlugin(ABC):
    """领域插件接口 - V3.0架构"""

    @property
    @abstractmethod
    def domain(self) -> str:
        """领域标识（如 "home", "office", "health"）"""
        pass

    @property
    def description(self) -> str:
        """领域描述"""
        return f"{self.domain} 领域插件"

    @property
    def version(self) -> str:
        """插件版本"""
        return "1.0"

    def can_handle(self, intent: str) -> bool:
        """
        判断是否能处理该intent

        V3.0策略：检查intent中是否包含本领域的设备ID
        子类可覆盖实现更复杂的逻辑（如LLM分类）
        """
        return True  # 默认全接受（由default_domain兜底）

    async def pre_process(self, session: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        """
        预处理钩子（在intent识别前调用）

        用途：
        - 注入领域特有的risk_policy
        - 修改session或ctx
        - 返回修改后的ctx
        """
        return ctx

    async def post_process(self, result: Any, session: Dict[str, Any]) -> Any:
        """
        后处理钩子（在执行完成后调用）

        用途：
        - 修改result（如添加领域特定信息）
        - 记录日志
        - 返回修改后的result
        """
        return result

    def get_metadata(self) -> Dict[str, Any]:
        """返回插件元数据"""
        return {
            "domain": self.domain,
            "description": self.description,
            "version": self.version,
            "capabilities": self._get_capabilities()
        }

    def _get_capabilities(self) -> Dict[str, Any]:
        """子类可覆盖以返回具体能力"""
        return {}

    async def initialize(self):
        """初始化插件（可选）"""
        pass
```

**ComposableAgent核心实现**

**文件**：`application/multi_agent/composable.py`（177行）

```python
# modules/control_agent/application/multi_agent/composable.py
from typing import Dict, Any, List, Optional
from .domain_plugin import DomainPlugin
from ..state_machine import run as state_machine_run

class ComposableAgent:
    """可组合Agent - 支持多领域插件动态路由

    核心职责：
    1. 注册管理多个DomainPlugin
    2. 根据intent或显式domain参数选择插件
    3. 调用选中插件的钩子（pre/post处理）
    4. 委托给state_machine执行核心逻辑
    """

    def __init__(self, plugins: List[DomainPlugin], default_domain: str = "home"):
        """初始化ComposableAgent

        Args:
            plugins: 领域插件列表
            default_domain: 默认领域（当无法判断时使用）
        """
        self.plugins = plugins
        self.default_domain = default_domain
        self._plugin_map: Dict[str, DomainPlugin] = {}

    async def initialize(self):
        """初始化所有插件（建立domain → plugin映射）"""
        for plugin in self.plugins:
            self._plugin_map[plugin.domain] = plugin

    def select_plugin(
        self,
        intent: Optional[str] = None,
        explicit_domain: Optional[str] = None
    ) -> DomainPlugin:
        """选择合适的插件

        选择策略（优先级从高到低）：
        1. 如果有explicit_domain，直接返回对应插件
        2. 否则，遍历所有插件调用can_handle(intent)
        3. 如果都不匹配，返回default_domain插件
        """
        # 1. 显式domain优先
        if explicit_domain and explicit_domain in self._plugin_map:
            return self._plugin_map[explicit_domain]

        # 2. 基于intent自动选择
        if intent:
            for plugin in self.plugins:
                if plugin.can_handle(intent):
                    return plugin

        # 3. 默认domain兜底
        return self._plugin_map.get(
            self.default_domain,
            self.plugins[0] if self.plugins else None
        )

    async def handle(
        self,
        intent_text: str,
        user_id: List[str],
        memory_domain: Optional[str],
        run_id: Optional[str],
        ctx: Dict[str, Any],
        agent_domain: Optional[str] = None
    ) -> ControlResult:
        """处理用户请求（ComposableAgent的主入口）

        流程：
        1. 选择插件（基于agent_domain或自动检测）
        2. 调用插件的pre_process钩子
        3. 设置session["agent_domain"]
        4. 调用state_machine.run执行核心逻辑
        5. 调用插件的post_process钩子
        """
        # 构建session
        session = {
            "user_id": user_id,
            "memory_domain": memory_domain,
            "run_id": run_id,
            "intent_text": intent_text,
            "agent_domain": agent_domain or self.default_domain
        }

        # 1. 选择插件
        plugin = self.select_plugin(
            intent=None,  # 第一阶段不做intent分析，仅用显式domain
            explicit_domain=agent_domain
        )

        # 边界检查：如果没有可用插件，返回失败
        if plugin is None:
            return ControlResult(
                status="failed",
                plan=None,
                execution_results=[],
                confirmation_request=None,
                error="无可用插件处理请求"
            )

        # 2. 预处理钩子（插件可修改ctx）
        ctx = await plugin.pre_process(session, ctx)

        # 3. 更新session中的agent_domain
        session["agent_domain"] = plugin.domain

        # 4. 调用state_machine执行核心逻辑
        result = await state_machine_run(session, ctx)

        # 5. 后处理钩子（插件可修改result）
        result = await plugin.post_process(result, session)

        return result

    def get_metadata(self) -> Dict[str, Any]:
        """获取ComposableAgent元数据"""
        return {
            "default_domain": self.default_domain,
            "plugins": [plugin.get_metadata() for plugin in self.plugins],
            "total_domains": len(self._plugin_map)
        }
```

#### 2.2.2 领域插件实现示例

**HomeDomainPlugin（家居领域插件）**

**文件**：`application/multi_agent/plugins/home_plugin.py`（117行）

```python
# modules/control_agent/application/multi_agent/plugins/home_plugin.py
from typing import Dict, Any
from ..domain_plugin import DomainPlugin
from ....prompts import get_registry

class HomeDomainPlugin(DomainPlugin):
    """家居领域插件

    职责：
    - 提供家居领域标识（"home"）
    - 判断intent是否属于家居领域
    - 注入家居特有的risk_policy
    """

    @property
    def domain(self) -> str:
        return "home"

    @property
    def description(self) -> str:
        return "Smart Home Control - 智能家居控制领域"

    def can_handle(self, intent: str) -> bool:
        """判断是否能处理该intent

        判断策略：
        - 检查intent中是否包含家居领域的典型设备ID
        - 如light, ac, curtain, lock, tv, speaker, humidifier, vacuum
        """
        # 从PromptRegistry获取家居领域设备列表
        registry = get_registry()
        devices = registry.get_entities(self.domain, "devices")
        home_device_ids = {d.get("id") for d in devices}

        # 检查intent中是否包含任何家居设备ID
        for device_id in home_device_ids:
            if device_id in intent:
                return True

        # 特殊情况：包含"light"/"lock"/"home"等家居关键词
        home_keywords = ["light", "lock", "home", "door", "window", "ac", "tv"]
        return any(kw in intent.lower() for kw in home_keywords)

    async def pre_process(self, session: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        """预处理钩子 - 注入家居特有的risk_policy"""
        if "risk_policy" not in ctx:
            registry = get_registry()
            risk_patterns = registry.get_risk_patterns(self.domain)
            ctx["risk_policy"] = {
                "security_devices_pattern": risk_patterns.get("high_risk_devices", "lock|door|alarm")
            }
        return ctx

    def get_metadata(self) -> Dict[str, Any]:
        """获取插件元数据"""
        registry = get_registry()
        devices = registry.get_entities(self.domain, "devices")

        return {
            "domain": self.domain,
            "description": self.description,
            "version": "1.0",
            "capabilities": {
                "supported_devices": len(devices),  # 8个设备类型
                "device_types": [d.get("id") for d in devices],
                "has_scene_support": False,  # 后续扩展
                "has_automation_support": False
            }
        }
```

**OfficeDomainPlugin（办公领域插件）**

**文件**：`application/multi_agent/plugins/office_plugin.py`（115行）

```python
# modules/control_agent/application/multi_agent/plugins/office_plugin.py
from typing import Dict, Any
from ..domain_plugin import DomainPlugin
from ....prompts import get_registry

class OfficeDomainPlugin(DomainPlugin):
    """办公领域插件

    职责：
    - 提供办公领域标识（"office"）
    - 判断intent是否属于办公领域
    - 注入办公特有的risk_policy
    """

    @property
    def domain(self) -> str:
        return "office"

    @property
    def description(self) -> str:
        return "Office Automation - 办公自动化领域"

    def can_handle(self, intent: str) -> bool:
        """判断是否能处理该intent

        判断策略：
        - 检查intent中是否包含办公领域的典型设备ID
        - 如projector, printer, conference_system, access_control
        """
        registry = get_registry()
        devices = registry.get_entities(self.domain, "devices")
        office_device_ids = {d.get("id") for d in devices}

        for device_id in office_device_ids:
            if device_id in intent:
                return True

        # 特殊情况：包含办公关键词
        office_keywords = ["office", "meeting", "projector", "printer", "conference", "access_control"]
        return any(kw in intent.lower() for kw in office_keywords)

    async def pre_process(self, session: Dict[str, Any], ctx: Dict[str, Any]) -> Dict[str, Any]:
        """预处理钩子 - 注入办公特有的risk_policy"""
        if "risk_policy" not in ctx:
            registry = get_registry()
            risk_patterns = registry.get_risk_patterns(self.domain)
            ctx["risk_policy"] = {
                "security_devices_pattern": risk_patterns.get("high_risk_devices", "access_control|door")
            }
        return ctx

    def get_metadata(self) -> Dict[str, Any]:
        """获取插件元数据"""
        registry = get_registry()
        devices = registry.get_entities(self.domain, "devices")

        return {
            "domain": self.domain,
            "description": self.description,
            "version": "1.0",
            "capabilities": {
                "supported_devices": len(devices),  # 6个设备类型
                "device_types": [d.get("id") for d in devices],
                "has_meeting_booking": False,  # 后续扩展
                "has_access_control": True
            }
        }
```

#### 2.2.3 组装使用示例（V3.0多领域版）

```python
# modules/control_agent/application/agent.py
from .multi_agent import ComposableAgent, HomeDomainPlugin, OfficeDomainPlugin

async def create_composable_agent() -> ComposableAgent:
    """创建多领域可组合Agent

    V3.0架构：
    - 不再需要LLMClient/TaskClient等依赖（由state_machine提供）
    - 插件只负责领域识别与上下文注入
    - 实际执行由state_machine统一编排
    """
    # 创建领域插件实例
    plugins = [
        HomeDomainPlugin(),
        OfficeDomainPlugin()
        # 后续可扩展：HealthDomainPlugin(), EducationDomainPlugin()等
    ]

    # 组装Agent
    agent = ComposableAgent(
        plugins=plugins,
        default_domain="home"  # 默认回退到家居领域
    )

    await agent.initialize()

    return agent

# 使用示例1：显式指定领域
agent = await create_composable_agent()

# 家居场景
result_home = await agent.handle(
    intent_text="把客厅灯打开",
    user_id=["u1"],
    memory_domain="home",
    run_id="r1",
    ctx={"memory_port": memory_port, "device_port": device_port},
    agent_domain="home"  # 显式指定家居领域
)
# 执行流程：
# 1. select_plugin() → 选中HomeDomainPlugin
# 2. pre_process() → 注入家居risk_policy（lock|door|alarm高风险）
# 3. state_machine.run() → 执行intent识别→计划→风险→执行
# 4. post_process() → 返回结果

# 办公场景
result_office = await agent.handle(
    intent_text="打开会议室投影仪",
    user_id=["u1"],
    memory_domain="office",
    run_id="r2",
    ctx={"memory_port": memory_port, "device_port": device_port},
    agent_domain="office"  # 显式指定办公领域
)

# 使用示例2：自动领域检测
result_auto = await agent.handle(
    intent_text="锁门",
    user_id=["u1"],
    memory_domain="home",
    run_id="r3",
    ctx={"memory_port": memory_port, "device_port": device_port}
    # 不提供agent_domain，依赖can_handle()自动识别
    # HomeDomainPlugin.can_handle("lock") → True（包含"lock"关键词）
    # 自动选中HomeDomainPlugin
)

# 使用示例3：跨领域切换
for i, (intent, domain) in enumerate([
    ("把客厅灯打开", "home"),
    ("打开会议室投影仪", "office"),
    ("锁门", "home"),
    ("使用打印机打印", "office")
]):
    result = await agent.handle(
        intent_text=intent,
        user_id=["u1"],
        memory_domain=domain,
        run_id=f"r{i}",
        ctx={"memory_port": memory_port, "device_port": device_port},
        agent_domain=domain
    )
    # Agent自动切换插件，调用对应领域的pre_process注入策略
```

---

### 2.3 Docker沙箱执行系统（Sandbox）

**设计思想**：借鉴Codex的多层沙箱策略，支持ReadOnly/WorkspaceWrite/FullAccess三档。

```python
# modules/control_agent/infra/sandbox.py
import docker
from enum import Enum
from dataclasses import dataclass
from typing import Dict, Any, List, Optional

class SandboxPolicy(Enum):
    """沙箱策略 - Codex风格"""
    READ_ONLY = "read-only"  # 只读文件系统
    WORKSPACE_WRITE = "workspace-write"  # 只能写入/workspace
    FULL_ACCESS = "full-access"  # 完全访问（危险，需确认）

@dataclass
class SandboxConfig:
    """沙箱配置"""
    policy: SandboxPolicy
    cpu_limit: str = "1.0"  # CPU核数
    memory_limit: str = "512m"
    timeout_seconds: int = 30
    network_disabled: bool = True
    writable_roots: List[str] = None
    environment: Dict[str, str] = None

class DockerSandbox:
    """Docker沙箱执行器"""

    def __init__(self, config: SandboxConfig):
        self.config = config
        self.client = docker.from_env()

    async def execute(
        self,
        code: str,
        language: str = "python"
    ) -> Dict[str, Any]:
        """
        在沙箱中执行代码

        Args:
            code: 代码内容
            language: 语言（python/bash/node等）

        Returns:
            执行结果（status/stdout/stderr/execution_time_ms）
        """
        # 选择镜像
        image = self._select_image(language)

        # 构建容器配置
        container_config = self._build_container_config(language)

        try:
            # 创建并启动容器
            container = self.client.containers.run(
                image=image,
                command=self._build_command(language, code),
                detach=True,
                **container_config
            )

            # 等待执行完成（带超时）
            result = await self._wait_with_timeout(
                container,
                self.config.timeout_seconds
            )

            # 收集输出
            stdout = container.logs(stdout=True, stderr=False).decode()
            stderr = container.logs(stdout=False, stderr=True).decode()

            return {
                "status": "success" if result["StatusCode"] == 0 else "failed",
                "exit_code": result["StatusCode"],
                "stdout": stdout,
                "stderr": stderr,
                "execution_time_ms": int(result.get("Duration", 0) * 1000)
            }

        except docker.errors.ContainerError as e:
            return {
                "status": "failed",
                "error": str(e),
                "stderr": e.stderr.decode() if e.stderr else ""
            }

        finally:
            # 清理容器
            try:
                container.remove(force=True)
            except:
                pass

    def _build_container_config(self, language: str) -> Dict:
        """构建容器配置（资源限制+安全策略）"""
        config = {
            # CPU限制
            "cpu_quota": int(float(self.config.cpu_limit) * 100000),
            "cpu_period": 100000,

            # 内存限制
            "mem_limit": self.config.memory_limit,
            "memswap_limit": self.config.memory_limit,  # 禁用swap

            # 网络限制
            "network_disabled": self.config.network_disabled,

            # 进程限制
            "pids_limit": 50,

            # 安全选项
            "security_opt": ["no-new-privileges:true"],
            "cap_drop": ["ALL"],  # 移除所有Linux capabilities

            # 只读文件系统
            "read_only": self.config.policy == SandboxPolicy.READ_ONLY,
        }

        # 文件系统挂载（WorkspaceWrite模式）
        if self.config.policy == SandboxPolicy.WORKSPACE_WRITE:
            if self.config.writable_roots:
                config["volumes"] = {
                    self.config.writable_roots[0]: {
                        "bind": "/workspace",
                        "mode": "rw"
                    }
                }
                config["working_dir"] = "/workspace"

        # 环境变量
        if self.config.environment:
            config["environment"] = self.config.environment

        return config

    def _select_image(self, language: str) -> str:
        """选择Docker镜像"""
        images = {
            "python": "python:3.11-alpine",
            "bash": "bash:5.2-alpine",
            "node": "node:20-alpine"
        }
        return images.get(language, "python:3.11-alpine")

    def _build_command(self, language: str, code: str) -> List[str]:
        """构建执行命令"""
        if language == "python":
            return ["python", "-c", code]
        elif language == "bash":
            return ["bash", "-c", code]
        elif language == "node":
            return ["node", "-e", code]
        else:
            return ["python", "-c", code]

    async def _wait_with_timeout(self, container, timeout: int) -> Dict:
        """等待容器执行完成（带超时）"""
        try:
            return container.wait(timeout=timeout)
        except Exception:
            container.kill()
            raise TimeoutError(f"执行超时（{timeout}秒）")
```

**集成到Tool Executor**：

```python
# modules/control_agent/application/tool_executor.py
async def tool_executor_node(state: dict, task_client: "TaskClient") -> dict:
    """工具执行节点（隔离重算工具）"""
    tool_call = state["tool_calls"][0]

    if tool_call["name"] == "execute_code":
        # ✅ 安全：通过TaskClient提交到沙箱Worker
        handle = await task_client.submit(TaskRequest(
            tool_name="sandbox.execute",
            args={
                "code": tool_call["args"]["code"],
                "language": tool_call["args"].get("language", "python"),
                "policy": "read-only"  # 默认只读策略
            },
            timeout_seconds=30
        ))

        result = await task_client.wait(handle)

        return {
            "tool_results": [{
                "tool_call_id": tool_call["id"],
                "status": result.status,
                "output": result.output
            }]
        }

    # 其他工具...
```

**Sandbox Worker实现**：

```python
# workers/sandbox_worker.py
from celery import Celery
from modules.control_agent.infra.sandbox import DockerSandbox, SandboxConfig, SandboxPolicy

app = Celery('sandbox_worker', broker='redis://localhost:6379/0')

@app.task(bind=True, name='sandbox.execute')
def execute_in_sandbox(self, code: str, language: str, policy: str):
    """在沙箱中执行代码（Celery Worker）"""

    config = SandboxConfig(
        policy=SandboxPolicy[policy.upper().replace('-', '_')],
        cpu_limit="0.5",
        memory_limit="256m",
        timeout_seconds=30,
        network_disabled=True
    )

    sandbox = DockerSandbox(config)

    # 同步执行（Worker进程）
    result = asyncio.run(sandbox.execute(code, language))

    return result
```

---

### 2.4 事件流架构（Event Streaming）

**设计思想**：借鉴Tarko的事件流设计，实现SSE实时进度推送。

```python
# modules/control_agent/application/event_stream.py
from enum import Enum
from typing import AsyncIterator, Dict, Any
from dataclasses import dataclass, field
import time

class EventType(Enum):
    """事件类型 - Tarko风格"""
    # 生命周期
    AGENT_RUN_START = "agent_run_start"
    AGENT_RUN_END = "agent_run_end"

    # 推理
    ASSISTANT_THINKING = "assistant_thinking"
    ASSISTANT_MESSAGE = "assistant_message"

    # 工具
    TOOL_CALL = "tool_call"
    TOOL_RESULT = "tool_result"

    # 计划
    PLAN_START = "plan_start"
    PLAN_UPDATE = "plan_update"
    PLAN_FINISH = "plan_finish"

    # 确认
    CONFIRMATION_REQUEST = "confirmation_request"
    CONFIRMATION_RESPONSE = "confirmation_response"

    # 最终结果
    FINAL_ANSWER = "final_answer"

@dataclass
class AgentEvent:
    """Agent事件"""
    type: EventType
    data: Dict[str, Any]
    timestamp: float = field(default_factory=time.time)

class EventStreamAgent:
    """支持事件流的Agent包装器"""

    def __init__(self, base_agent: ComposableAgent):
        self.base_agent = base_agent
        self.event_queue = asyncio.Queue()

    async def run_streaming(
        self,
        user_input: str,
        context: Dict[str, Any]
    ) -> AsyncIterator[AgentEvent]:
        """
        流式执行Agent（产出事件流）

        Yields:
            AgentEvent: 实时事件
        """
        # 发送开始事件
        await self._emit(EventType.AGENT_RUN_START, {
            "user_input": user_input,
            "context": context
        })

        # 启动后台任务执行Agent
        task = asyncio.create_task(
            self._run_agent_background(user_input, context)
        )

        # 持续产出事件
        while True:
            try:
                event = await asyncio.wait_for(
                    self.event_queue.get(),
                    timeout=0.5
                )
                yield event

                # 结束条件
                if event.type == EventType.AGENT_RUN_END:
                    break

            except asyncio.TimeoutError:
                # 心跳事件（防止SSE超时）
                yield AgentEvent(
                    type=EventType.ASSISTANT_THINKING,
                    data={"message": "processing..."}
                )

        await task

    async def _run_agent_background(self, user_input: str, context: Dict[str, Any]):
        """后台执行Agent（产生事件）"""
        try:
            # Hook: 计划生成
            await self._emit(EventType.PLAN_START, {
                "message": "正在生成执行计划..."
            })

            # 执行Agent（需要修改base_agent支持钩子）
            result = await self._execute_with_hooks(user_input, context)

            # 发送最终结果
            await self._emit(EventType.FINAL_ANSWER, {
                "content": result["content"],
                "actions_executed": result.get("actions_executed", [])
            })

        except Exception as e:
            await self._emit(EventType.AGENT_RUN_END, {
                "status": "failed",
                "error": str(e)
            })

        finally:
            await self._emit(EventType.AGENT_RUN_END, {
                "status": "completed"
            })

    async def _execute_with_hooks(self, user_input: str, context: Dict) -> Dict:
        """执行Agent并发送事件（需要在base_agent中插入钩子）"""

        # 这里需要修改ComposableAgent，在关键步骤插入事件发送
        # 例如：在_execute_tool_calls中发送TOOL_CALL和TOOL_RESULT事件

        # 简化示例：
        result = await self.base_agent.run(user_input, context, stream=False)

        return result

    async def _emit(self, event_type: EventType, data: Dict[str, Any]):
        """发送事件到队列"""
        await self.event_queue.put(AgentEvent(
            type=event_type,
            data=data
        ))
```

**SSE接口实现**：

```python
# interfaces/web/router.py
from fastapi import FastAPI
from fastapi.responses import StreamingResponse
import json

app = FastAPI()

@app.post("/agent/stream")
async def agent_stream(request: ControlRequest):
    """SSE流式接口"""

    agent = create_event_stream_agent()  # 获取EventStreamAgent实例

    async def event_generator():
        """SSE事件生成器"""
        async for event in agent.run_streaming(
            request.intent,
            request.context
        ):
            # 转换为SSE格式
            sse_data = f"event: {event.type.value}\n"
            sse_data += f"data: {json.dumps(event.data, ensure_ascii=False)}\n\n"
            yield sse_data

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no"  # 禁用Nginx缓冲
        }
    )
```

**前端使用示例**：

```javascript
// 前端连接SSE
const eventSource = new EventSource('/agent/stream', {
  method: 'POST',
  body: JSON.stringify({
    intent: '回家模式',
    context: {...}
  })
});

// 监听不同事件
eventSource.addEventListener('agent_run_start', (e) => {
  const data = JSON.parse(e.data);
  console.log('Agent开始执行', data);
  updateUI({status: 'running'});
});

eventSource.addEventListener('plan_update', (e) => {
  const plan = JSON.parse(e.data);
  displayPlan(plan);  // 显示执行计划
  updateProgress(0.2);
});

eventSource.addEventListener('tool_call', (e) => {
  const tool = JSON.parse(e.data);
  addLog(`正在调用: ${tool.tool_name}...`);
  updateProgress(tool.progress);
});

eventSource.addEventListener('tool_result', (e) => {
  const result = JSON.parse(e.data);
  addLog(`完成: ${result.tool_name}`);
  updateProgress(result.progress);
});

eventSource.addEventListener('confirmation_request', (e) => {
  const req = JSON.parse(e.data);
  showConfirmDialog(req);  // 显示确认对话框
});

eventSource.addEventListener('final_answer', (e) => {
  const answer = JSON.parse(e.data);
  displayResult(answer.content);
  updateProgress(1.0);
  eventSource.close();
});
```

---

## 三、数据流与状态转换

### 3.1 完整数据流图

```mermaid
graph TB
    START([用户请求]) --> ROUTER{复杂度路由}

    ROUTER -->|简单| SIMPLE[单Agent模式]
    ROUTER -->|中等| TOOL[工具调用模式]
    ROUTER -->|复杂| MULTI[多Agent模式]

    subgraph "单Agent流程"
        SIMPLE --> RET1[Memory检索]
        RET1 --> REASON1[LLM推理]
        REASON1 --> RESP1[直接响应]
    end

    subgraph "工具调用流程"
        TOOL --> RET2[Memory检索]
        RET2 --> COMPRESS{Token检查}
        COMPRESS -->|超限| COMPACT[自动压缩]
        COMPRESS -->|正常| REASON2
        COMPACT --> REASON2[LLM推理]
        REASON2 --> TOOL_CALL[工具调用]
        TOOL_CALL --> HEAVY{重算工具?}
        HEAVY -->|是| TASK_Q[TaskClient队列]
        HEAVY -->|否| DIRECT[直接执行]
        TASK_Q --> SANDBOX[Docker沙箱]
        SANDBOX --> RESULT
        DIRECT --> RESULT[工具结果]
        RESULT --> WRITE[Memory写入]
        WRITE --> RESP2[生成响应]
    end

    subgraph "多Agent流程"
        MULTI --> RET3[Memory检索]
        RET3 --> DECOMPOSE[任务分解]
        DECOMPOSE --> PLANNER[PlannerAgent]
        DECOMPOSE --> RISK[RiskAgent]
        DECOMPOSE --> DEVICE[DeviceAgent]
        PLANNER --> PLAN[生成计划]
        RISK --> ASSESS[风险评估]
        ASSESS --> CONFIRM_Q{需确认?}
        CONFIRM_Q -->|是| WAIT[等待用户确认]
        CONFIRM_Q -->|否| EXEC
        WAIT -->|同意| EXEC[DeviceAgent执行]
        WAIT -->|拒绝| FEEDBACK[记录反馈]
        EXEC --> AGGREGATE[结果聚合]
        FEEDBACK --> AGGREGATE
        AGGREGATE --> WRITE3[Memory写入]
        WRITE3 --> RESP3[生成响应]
    end

    RESP1 --> END([返回结果])
    RESP2 --> END
    RESP3 --> END

    style ROUTER fill:#FF9800
    style COMPRESS fill:#2196F3
    style SANDBOX fill:#f44336
    style CONFIRM_Q fill:#9C27B0
```

### 3.2 状态机转换表

| 当前状态 | 触发条件 | 动作 | 下一状态 |
|---------|---------|------|---------|
| IDLE | 接收请求 | 初始化会话 | RETRIEVING_MEMORY |
| RETRIEVING_MEMORY | Memory.search完成 | 构建上下文 | UNDERSTANDING_INTENT |
| UNDERSTANDING_INTENT | 意图理解完成 | 选择模式 | PLANNING/REASONING |
| PLANNING | 计划生成完成 | 风险评估 | ASSESSING_RISK |
| ASSESSING_RISK | 风险评估完成 | 判断风险等级 | REQUESTING_CONFIRMATION/EXECUTING |
| REQUESTING_CONFIRMATION | 用户确认 | 记录确认 | EXECUTING |
| REQUESTING_CONFIRMATION | 用户拒绝 | 记录反馈 | RECORDING_FEEDBACK |
| EXECUTING | 动作执行完成 | 聚合结果 | UPDATING_MEMORY |
| UPDATING_MEMORY | Memory.write完成 | 生成响应 | GENERATING_RESPONSE |
| GENERATING_RESPONSE | 响应生成完成 | 返回结果 | COMPLETED |
| RECORDING_FEEDBACK | 反馈记录完成 | 生成响应 | GENERATING_RESPONSE |

### 3.3 Token预算分配策略

```mermaid
%%{init: {'theme':'base', 'themeVariables': { 'pieStrokeWidth': '2px'}}}%%
pie title Token预算分配 (总计128K，实际使用<80%)
    "系统提示" : 1000
    "L0永久记忆" : 3000
    "L1会话记忆" : 5000
    "L2循环记忆" : 10000
    "Memory上下文" : 15000
    "对话历史" : 30000
    "当前消息" : 2000
    "响应预留" : 8000
    "缓冲区" : 28000
```

**动态调整策略**：
1. **优先级**：L0 > Memory > L1 > 对话历史 > L2 > L3
2. **压缩触发**：实际使用>80%（~100K tokens）
3. **压缩动作**：
   - 对话历史压缩为摘要（保留最近5条）
   - L2/L3按TTL清理过期条目
   - Memory上下文应用滑动窗口

---

## 四、模块集成指南

### 4.1 与Memory模块集成

```python
# modules/control_agent/application/agent.py
from modules.memory.ports.memory_port import MemoryPort
from modules.memory.contracts.memory_models import MemoryEntry, SearchFilters

class ControlAgent:
    def __init__(self, memory_port: MemoryPort, ...):
        self.memory_port = memory_port

    async def retrieve_context(self, intent: str, context: Dict) -> Dict:
        """检索相关记忆上下文"""

        # 构建过滤器（三键隔离）
        filters = SearchFilters(
            user_id=context["user_id"],  # list[str]
            memory_domain=context.get("memory_domain", "general"),
            run_id=context.get("run_id"),  # Optional
            modality=["text", "structured"],  # 排除image/audio
            importance_range={"gte": 0.5},  # 只要重要记忆
            time_range={"gte": "7d"}  # 最近7天
        )

        # 执行检索（ANN + 图邻域扩展）
        result = await self.memory_port.search(
            query=intent,
            topk=20,
            filters=filters,
            expand_graph=True,  # 启用图关系扩展
            threshold=0.7  # 相似度阈值
        )

        return {
            "hits": result.hits,
            "neighbors": result.neighbors,
            "hints": result.hints  # 格式化后的提示文本
        }

    async def write_execution_result(self, plan: Dict, results: List[Dict]):
        """将执行结果写入记忆"""

        entries = []

        # 情节记忆：具体执行过程
        entries.append(MemoryEntry(
            kind="episodic",
            modality="structured",
            content={
                "plan_id": plan["plan_id"],
                "actions": plan["actions"],
                "results": results,
                "success": all(r["status"] == "success" for r in results)
            },
            metadata={
                "user_id": ["current_user"],
                "memory_domain": "control",
                "run_id": "current_session",
                "importance": 0.7,
                "source": "control_agent"
            }
        ))

        # 语义记忆：提炼偏好
        if self._detect_preference(results):
            pref = self._extract_preference(results)
            entries.append(MemoryEntry(
                kind="semantic",
                modality="text",
                content=pref["description"],
                metadata={
                    "user_id": ["current_user"],
                    "memory_domain": "control",
                    "importance": 0.9,
                    "stability": 0.8,  # 偏好稳定
                    "source": "control_agent"
                }
            ))

        # 批量写入
        version = await self.memory_port.write(entries)

        return version
```

### 4.2 与CAL Gateway集成

```python
# modules/control_agent/application/agent.py
from modules.cal_gateway.ports.device_port import DevicePort
from shared.types.devices import Action, DeviceResult

class ControlAgent:
    def __init__(self, device_port: DevicePort, ...):
        self.device_port = device_port

    async def execute_plan(self, plan: Dict) -> List[DeviceResult]:
        """执行设备控制计划"""

        results = []

        # 按执行顺序（拓扑排序）
        for layer in plan["execution_order"]:
            # 并行执行同一层的动作
            layer_tasks = []

            for action_id in layer:
                action = next(a for a in plan["actions"] if a["id"] == action_id)

                # 构建Action对象
                device_action = Action(
                    id=action["id"],
                    target=action["target"],
                    name=action["operation"],
                    args=action["args"],
                    risk_level=action.get("risk_level", "low"),
                    timeout_seconds=action.get("timeout_seconds", 30)
                )

                # 提交任务
                layer_tasks.append(
                    self.device_port.execute(device_action)
                )

            # 等待当前层完成
            layer_results = await asyncio.gather(*layer_tasks, return_exceptions=True)
            results.extend(layer_results)

            # 检查是否有关键动作失败
            for action, result in zip(layer, layer_results):
                if isinstance(result, Exception):
                    # 异常处理
                    logger.error(f"Action {action} failed: {result}")
                    if action.get("critical", False):
                        # 关键动作失败，终止执行
                        return results

                elif result.status == "failed" and action.get("critical", False):
                    # 关键动作失败，终止执行
                    return results

        return results
```

### 4.3 与Event Bus集成

```python
# modules/control_agent/application/agent.py
from modules.event_bus.ports.event_bus_port import EventBusPort
from shared.types.events import Event

class ControlAgent:
    def __init__(self, event_bus: EventBusPort, ...):
        self.event_bus = event_bus

    async def start(self):
        """启动Agent（订阅事件）"""

        # 订阅Observer提案事件
        await self.event_bus.subscribe(
            "observer.proposal",
            self._on_observer_proposal
        )

        # 订阅用户请求事件
        await self.event_bus.subscribe(
            "user.request",
            self._on_user_request
        )

    async def _on_observer_proposal(self, event: Event):
        """处理Observer提案"""
        proposal = event.payload.get("proposal")

        if proposal.get("requires_confirmation"):
            # 需要确认：发布确认请求事件
            await self.event_bus.publish(
                "control.confirmation_request",
                Event(
                    type="system_alert",
                    source="control_agent",
                    payload={
                        "proposal_id": proposal["id"],
                        "actions": proposal["actions"],
                        "reason": proposal["reason"]
                    }
                )
            )
        else:
            # 低风险：直接执行
            await self.run(proposal["intent"], proposal.get("context", {}))

    async def publish_result(self, result: Dict):
        """发布执行结果事件"""
        await self.event_bus.publish(
            "control.execution_complete",
            Event(
                type="device_state",
                source="control_agent",
                payload=result
            )
        )
```

---

## 五、先进特性实现路线图

### 5.1 P0必做（2周内完成）

| 特性 | 目标 | 验收标准 |
|-----|------|---------|
| **上下文自动压缩** | Token使用率>80%触发 | 手动触发 + 自动触发均成功 |
| **Docker沙箱** | 隔离执行代码 | 恶意代码无法逃逸 |
| **任务队列隔离** | 重算工具进程隔离 | TaskClient提交+Worker执行 |
| **事件流SSE** | 实时进度推送 | 前端显示每一步 |

**实现顺序**：
1. Day 1-3: 上下文压缩器 + 单元测试
2. Day 4-6: Docker沙箱 + Celery Worker
3. Day 7-9: TaskClient + 任务队列
4. Day 10-12: EventStream + SSE接口
5. Day 13-14: 集成测试 + 端到端验证

### 5.2 P1重要（1个月内完成）

| 特性 | 目标 | WOW场景 |
|-----|------|---------|
| **分层记忆管理** | L0-L3四层 | 50+轮长对话不失忆 |
| **多模态滑窗** | 图片/音频优化 | 视频分析任务不爆内存 |
| **ComposableAgent** | 多专家协作 | 复杂任务自动分解 |

**实现顺序**：
1. Week 3: LayeredMemoryManager + 集成到ContextBuilder
2. Week 4: MultimodalSlidingWindow + Vision描述生成
3. Week 5-6: ComposableAgent + 5个核心插件（Planner/Risk/Device/Scene/Memory）
4. Week 7: 端到端场景测试

### 5.3 P2优化（2个月内完成）

| 特性 | 目标 | 提升 |
|-----|------|------|
| **性能调优** | P95延迟<2s | 50%延迟降低 |
| **缓存命中优化** | 热点查询缓存 | 30%请求命中缓存 |
| **前端可视化** | 执行轨迹图 | 用户体验提升 |

### 5.4 功能扩展（可插拔，按需实现）

```python
# 保留可插拔接口，后续实现
class FutureFeatures:
    """未来功能扩展接口"""

    # Codex风格特性
    code_review_plugin: Optional[CodeReviewPlugin] = None
    apply_patch_plugin: Optional[ApplyPatchPlugin] = None

    # UI-TARS风格特性
    gui_control_plugin: Optional[GUIControlPlugin] = None
    game_agent_plugin: Optional[GameAgentPlugin] = None

    # 原创特性
    voice_interaction_plugin: Optional[VoicePlugin] = None
    video_analysis_plugin: Optional[VideoAnalysisPlugin] = None
```

---

## 六、WOW场景演示

### 场景1：永不失忆的长对话

```python
# 用户持续50轮对话
for i in range(50):
    response = await agent.run(f"第{i+1}轮：调整客厅灯光亮度为{70+i}%")

    # 验证：第50轮时仍能引用第1轮的内容
    if i == 49:
        response = await agent.run("把灯光调回第1轮时的亮度")
        # ✅ Agent成功回忆起第1轮的70%亮度设定
```

**内部机制**：
1. 第10轮触发首次压缩（Token使用率>80%）
2. 前9轮对话压缩为摘要，写入L0永久层
3. 第20轮再次压缩，摘要累积
4. 第50轮查询时，从L0检索到完整历史摘要
5. 成功定位第1轮的亮度设定

### 场景2：安全执行任意代码

```python
# 用户请求执行Python代码
response = await agent.run("""
请执行以下代码：
```python
import os
import sys

# 尝试恶意操作
os.system('rm -rf /')  # 尝试删除系统
sys.exit(1)  # 尝试退出进程
```
""")

# ✅ 代码在Docker沙箱中执行
# ✅ 恶意操作被隔离，主进程不受影响
# ✅ 返回执行结果（失败，权限不足）
```

**安全保障**：
1. 代码提交到TaskClient
2. Worker在Docker容器中执行
3. 容器配置：只读文件系统 + 无网络 + 资源限制
4. 恶意操作被容器隔离，无法影响主机

### 场景3：复杂场景一次完成

```python
# 用户请求复杂场景
response = await agent.run("""
晚安模式：
1. 分析我今天的活动记录
2. 生成活动总结HTML报告
3. 根据分析结果，自动调整以下设备：
   - 关闭所有灯光
   - 空调设为睡眠模式（26度）
   - 播放助眠音乐
   - 启用防盗报警
""")

# ✅ 内部流程（自动分解）：
# 1. PlannerAgent: 生成包含4个子任务的计划
# 2. RiskAgent: 评估防盗报警为高风险
# 3. MemoryAgent: 检索今天的活动记录
# 4. AnalysisAgent: 分析活动模式（并行）
# 5. ReportAgent: 生成HTML报告（并行）
# 6. ConfirmationGate: 请求用户确认防盗报警
# 7. DeviceAgent: 并行执行4个设备动作
# 8. Memory写入: 记录执行结果和偏好
```

### 场景4：实时进度可视化

```javascript
// 前端连接SSE
const eventSource = new EventSource('/agent/stream');

// 显示实时进度
eventSource.addEventListener('plan_update', (e) => {
  const plan = JSON.parse(e.data);
  // 显示：
  // ✅ 步骤1/4: 检索活动记录... (20%)
  displayProgress(plan);
});

eventSource.addEventListener('tool_call', (e) => {
  const tool = JSON.parse(e.data);
  // 显示：
  // ✅ 正在调用: memory.search
  // ✅ 正在调用: generate_html_report (并行)
  addLog(tool);
});

eventSource.addEventListener('tool_result', (e) => {
  const result = JSON.parse(e.data);
  // 显示：
  // ✅ 完成: memory.search (已找到50条记录) (40%)
  // ✅ 完成: generate_html_report (报告已生成) (60%)
  updateProgress(result);
});

eventSource.addEventListener('confirmation_request', (e) => {
  const req = JSON.parse(e.data);
  // 显示确认对话框：
  // "⚠️ 即将启用防盗报警，是否继续？"
  showConfirmDialog(req);
});

eventSource.addEventListener('final_answer', (e) => {
  const answer = JSON.parse(e.data);
  // 显示：
  // ✅ 已完成！共执行4个动作，耗时3.2秒
  // 📄 活动报告已生成：[点击查看]
  displayResult(answer);
});
```

---

## 七、性能与可靠性

### 7.1 性能目标

| 指标 | 目标 | 测量方式 |
|-----|------|---------|
| **端到端延迟** | P95 < 2s | Prometheus histogram |
| **Memory检索** | P95 < 500ms | Memory Service内部指标 |
| **设备执行** | P95 < 1s | CAL Gateway内部指标 |
| **上下文压缩** | < 200ms | ConversationCompressor计时 |
| **并发处理** | > 10 req/s | 压测工具 |

### 7.2 可靠性保障

```python
# modules/control_agent/application/resilience.py
from tenacity import retry, stop_after_attempt, wait_exponential

class ResilientControlAgent:
    """可靠性增强版Agent"""

    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=2, max=10)
    )
    async def execute_with_retry(self, action: Action) -> DeviceResult:
        """带重试的动作执行"""
        return await self.device_port.execute(action)

    async def execute_with_fallback(self, request: ControlRequest):
        """带降级的请求处理"""
        try:
            # 尝试完整流程
            return await self.run(request.intent, request.context)

        except MemoryServiceUnavailable:
            # 降级：使用空上下文
            logger.warning("Memory service unavailable, using empty context")
            return await self.run(request.intent, {})

        except LLMServiceUnavailable:
            # 降级：使用规则引擎
            logger.warning("LLM service unavailable, using rule engine")
            return await self.rule_engine.process(request)

        except Exception as e:
            # 兜底：返回错误响应
            logger.error(f"Agent execution failed: {e}")
            return ControlResult.error(str(e))

    async def execute_with_timeout(self, request: ControlRequest):
        """带超时的请求处理"""
        try:
            async with asyncio.timeout(30):
                return await self.run(request.intent, request.context)

        except asyncio.TimeoutError:
            logger.error("Agent execution timeout (30s)")
            return ControlResult.timeout()
```

### 7.3 幂等性保证

```python
# modules/control_agent/application/idempotency.py
class IdempotencyManager:
    """幂等性管理器"""

    def __init__(self, cache: "CachePort"):
        self.cache = cache

    async def is_duplicate(self, request_id: str) -> bool:
        """检查是否为重复请求"""
        key = f"idempotency:{request_id}"
        return await self.cache.exists(key)

    async def record_request(self, request_id: str, result: ControlResult):
        """记录请求结果（24小时过期）"""
        key = f"idempotency:{request_id}"
        await self.cache.set(key, result.dict(), ttl=86400)

    async def get_cached_result(self, request_id: str) -> Optional[ControlResult]:
        """获取缓存的结果"""
        key = f"idempotency:{request_id}"
        data = await self.cache.get(key)
        return ControlResult(**data) if data else None

# 集成到Agent
async def handle_request_with_idempotency(self, request: ControlRequest):
    """带幂等性的请求处理"""

    # 检查重复
    if await self.idempotency.is_duplicate(request.request_id):
        logger.info(f"Duplicate request {request.request_id}, returning cached result")
        return await self.idempotency.get_cached_result(request.request_id)

    # 执行请求
    result = await self.run(request.intent, request.context)

    # 记录结果
    await self.idempotency.record_request(request.request_id, result)

    return result
```

---

## 八、可观测性

### 8.1 指标体系

```python
# modules/control_agent/observability/metrics.py
from prometheus_client import Counter, Histogram, Gauge

# 请求计数
control_requests_total = Counter(
    'control_requests_total',
    'Total control requests',
    ['type', 'status']
)

# 请求延迟
control_request_duration = Histogram(
    'control_request_duration_seconds',
    'Request duration',
    buckets=[0.1, 0.5, 1.0, 2.0, 5.0, 10.0]
)

# 上下文压缩
context_compressions_total = Counter(
    'context_compressions_total',
    'Total context compressions'
)

# Token使用
context_tokens_used = Gauge(
    'context_tokens_used',
    'Current context token usage'
)

# 确认请求
confirmations_total = Counter(
    'confirmations_total',
    'Total confirmations',
    ['approved']
)

# Agent工具调用
agent_tool_calls_total = Counter(
    'agent_tool_calls_total',
    'Total agent tool calls',
    ['plugin', 'tool', 'status']
)

# 沙箱执行
sandbox_executions_total = Counter(
    'sandbox_executions_total',
    'Total sandbox executions',
    ['policy', 'status']
)
```

### 8.2 分布式追踪

```python
# modules/control_agent/observability/tracing.py
from opentelemetry import trace
from opentelemetry.trace import Status, StatusCode

tracer = trace.get_tracer(__name__)

async def run_with_tracing(self, user_input: str, context: Dict):
    """带追踪的Agent执行"""

    with tracer.start_as_current_span("control_agent.run") as span:
        span.set_attribute("user_input", user_input)
        span.set_attribute("context.user_id", context.get("user_id"))

        try:
            # Memory检索
            with tracer.start_as_current_span("memory.search"):
                memory_slice = await self.memory_port.search(...)

            # 上下文构建
            with tracer.start_as_current_span("context.build"):
                llm_context = await self.context_builder.build(...)

            # LLM推理
            with tracer.start_as_current_span("llm.chat"):
                response = await self.llm_client.chat(...)

            # 工具执行
            if response.get("tool_calls"):
                with tracer.start_as_current_span("tools.execute"):
                    results = await self._execute_tool_calls(response["tool_calls"])

            span.set_status(Status(StatusCode.OK))
            return response

        except Exception as e:
            span.set_status(Status(StatusCode.ERROR, str(e)))
            span.record_exception(e)
            raise
```

### 8.3 结构化日志

```python
# modules/control_agent/observability/logging.py
import structlog

logger = structlog.get_logger()

async def run_with_logging(self, request: ControlRequest):
    """带结构化日志的Agent执行"""

    log = logger.bind(
        request_id=request.request_id,
        user_id=request.user_id,
        intent=request.intent
    )

    log.info("control_request_started")

    start_time = time.time()

    try:
        result = await self.run(request.intent, request.context)

        duration_ms = int((time.time() - start_time) * 1000)

        log.info(
            "control_request_completed",
            status=result.status,
            actions_count=len(result.actions_executed),
            duration_ms=duration_ms
        )

        return result

    except Exception as e:
        duration_ms = int((time.time() - start_time) * 1000)

        log.error(
            "control_request_failed",
            error=str(e),
            duration_ms=duration_ms
        )

        raise
```

---

## 九、部署与运维

### 9.1 Docker Compose部署

```yaml
# docker-compose.yml
version: '3.8'

services:
  control-agent:
    image: moyan/control-agent:latest
    depends_on:
      - redis
      - memory-service
      - cal-gateway
    environment:
      - MEMORY_SERVICE_URL=http://memory-service:8000
      - CAL_GATEWAY_URL=http://cal-gateway:8001
      - REDIS_URL=redis://redis:6379/0
    ports:
      - "8002:8000"
    volumes:
      - ./config:/app/config

  sandbox-worker:
    image: moyan/sandbox-worker:latest
    depends_on:
      - redis
    environment:
      - CELERY_BROKER_URL=redis://redis:6379/0
    volumes:
      - /var/run/docker.sock:/var/run/docker.sock  # Docker-in-Docker

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"

  prometheus:
    image: prom/prometheus:latest
    volumes:
      - ./prometheus.yml:/etc/prometheus/prometheus.yml
    ports:
      - "9090:9090"

  grafana:
    image: grafana/grafana:latest
    depends_on:
      - prometheus
    ports:
      - "3000:3000"
```

### 9.2 健康检查

```python
# interfaces/web/router.py
@app.get("/health")
async def health_check():
    """健康检查端点"""

    checks = {
        "memory": await memory_port.health(),
        "cal_gateway": await device_port.health(),
        "redis": await cache_port.health(),
        "sandbox_worker": await task_client.health()
    }

    all_healthy = all(c["status"] == "ok" for c in checks.values())

    return {
        "status": "ok" if all_healthy else "degraded",
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "checks": checks,
        "version": "2.0.0"
    }
```

---

## 十、总结

### 10.1 架构亮点

1. **上下文永不爆炸**：自动压缩 + L0-L3分层 + 多模态滑窗
2. **安全可靠执行**：Docker沙箱 + 任务队列隔离 + 多级重试
3. **多专家协作**：ComposableAgent插件化架构
4. **实时可观测**：SSE事件流 + 完整追踪 + 结构化日志
5. **智能进化**：执行结果自动回写记忆，形成学习闭环

### 10.2 与宏观框架对齐

```mermaid
graph TB
    subgraph "MOYAN宏观框架"
        USER[用户] --> CTRL[Control Agent]
        OBS[Observer Agent] --> CTRL
        MEM_AGENT[Memorization Agent] --> MEMORY
        CTRL <--> MEMORY[Memory<br/>Qdrant+Neo4j]
        CTRL --> CAL[CAL Gateway]
        CAL --> DEVICES[物理设备]
    end

    subgraph "Control Agent内部架构"
        CTRL --> COMPRESS[上下文压缩器]
        CTRL --> LAYERED[分层记忆管理]
        CTRL --> COMPOSER[ComposableAgent]
        CTRL --> SANDBOX[Docker沙箱]
        CTRL --> STREAM[事件流]
    end

    style CTRL fill:#4CAF50,stroke:#2E7D32,stroke-width:3px
```

### 10.3 未来展望

| 阶段 | 时间 | 里程碑 |
|-----|------|--------|
| **Alpha** | 2周 | P0特性完成，基础功能可用 |
| **Beta** | 1个月 | P1特性完成，WOW场景验证 |
| **RC** | 2个月 | P2优化完成，生产就绪 |
| **V2.0** | 3个月 | 功能扩展，插件生态 |

### 10.4 开发者上手指南

```bash
# 1. 克隆仓库
git clone https://github.com/moyan/agent_infra.git
cd agent_infra/modules/control_agent

# 2. 安装依赖
pip install -r requirements.txt

# 3. 启动依赖服务
docker-compose up -d redis memory-service cal-gateway

# 4. 运行Control Agent
python -m modules.control_agent.api.server

# 5. 测试WOW场景
python -m modules.control_agent.tests.wow_scenarios
```

---

**文档版本**：3.0 Multi-Domain Edition
**最后更新**：2025-10-01
**维护者**：MOYAN Control Agent Team

---

> **下一步阅读**：
- [上下文工程深度解析](./4-Context_Engineering_Deep_Dive.md)
- [多Agent协作实战](./5-Multi_Agent_Cookbook.md)
- [沙箱安全指南](./7-Sandbox_Security_Guide.md)
- [性能调优手册](./8-Performance_Tuning_Guide.md)

---

## 附：文档整合与废弃建议（与 01–08 文档的关系）

- 01-Overview_Architecture.md（建议保留为落地页）
  - 缩减重复图表，指向本统一架构的对应章节。
- 02-Data_Flow.md（建议合并后逐步废弃）
  - 关键序列图并入“数据流与状态转换”，原文标注 Deprecated。
- 03-Integration.md（建议暂保留，后整合为“接口手册”）
  - 待统一端口契约稳定后并入本文件“模块集成指南”。
- 04-Agent_Flow.md（建议保留，作为节点/组件深挖文档）
- 05-Abstract_Layers_and_File_Architecture.md（建议保留，代码分层与结构规范）
- 06-JoyAgent-JDGenie_后端Agent调研_与MOYAN对齐.md（保留，调研资料）
- appendix-01-Contracts_SSE_and_Tool_Schema.md（权威契约）
- 07-Agent_Tech_Benchmark.md / 07-External_Agent_Comparisons.md（保留，持续对标）
- 08-Control_Agent_Full_Design.md（内容已并入本统一架构，标注“合并完成，不再更新”）
