# 多Agent协作实战手册（Multi-Agent Cookbook）
> Archived (moved from docs/ on 2025-10-03)
> 对齐：1-Unified_Architecture.md

> **目标**：提供可落地的 ComposableAgent 开发指南，从零构建多专家协作系统
> **对齐**：MOYAN 统一架构 - 多Agent协作引擎（2.2节）
> **借鉴**：UI-TARS ComposableAgent + LangGraph Multi-Agent 最佳实践

---

## 零、为什么需要多Agent协作？

### 单Agent的局限性

```python
# ❌ 单Agent处理复杂场景的问题
async def single_agent_handle(request: str):
    """
    用户请求："晚安模式：关灯、空调睡眠模式、播放助眠音乐、启用防盗报警"

    单Agent需要：
    1. 解析4个不同领域的需求（照明/空调/音频/安防）
    2. 判断每个动作的风险等级
    3. 生成执行计划并确定依赖关系
    4. 执行多个设备控制
    5. 处理异常与回滚

    问题：
    - Prompt过载：所有能力都挤在一个系统提示中
    - 工具泛滥：30+工具定义让LLM选择混乱
    - 职责不清：错误处理逻辑散布各处
    - 难以扩展：增加新能力需要重写核心逻辑
    """
    pass
```

### ComposableAgent的优势

```python
# ✅ 多Agent协作：职责分离、并行执行、可组合

async def multi_agent_handle(request: str):
    """
    内部流程（自动分解）：

    1. PlannerAgent: 解析意图 → 生成4个子任务的DAG
    2. RiskAgent: 并行评估 → 发现"防盗报警"高风险
    3. MemoryAgent: 检索历史偏好 → "用户喜欢26度空调"
    4. ConfirmationGate: 请求用户确认高风险操作
    5. DeviceAgent: 并行执行4个设备控制
    6. SceneAgent: 记录场景模板供下次复用

    优势：
    - ✅ 每个Agent只关注自己的领域（单一职责）
    - ✅ 工具定义清晰（每个Agent 2-5个工具）
    - ✅ 并行执行（风险评估、记忆检索、计划生成同时进行）
    - ✅ 易于扩展（增加VideoAnalysisAgent不影响现有Agent）
    - ✅ 可观测性强（每个Agent的调用都可追踪）
    """
    pass
```

---

## 一、ComposableAgent架构核心

### 1.1 核心组件

```mermaid
graph TB
    subgraph "ComposableAgent核心"
        AGENT[ComposableAgent]
        PLUGINS[Agent Plugins Pool]
        TOOLS[Tool Registry]
        HOOKS[Lifecycle Hooks]
    end

    subgraph "专家插件"
        PLANNER[PlannerAgent<br/>计划生成]
        RISK[RiskAgent<br/>风险评估]
        DEVICE[DeviceAgent<br/>设备控制]
        SCENE[SceneAgent<br/>场景编排]
        MEMORY[MemoryAgent<br/>记忆管理]
    end

    subgraph "执行层"
        LLM[LLM Client]
        TASK[Task Client]
        MEM_PORT[Memory Port]
        DEV_PORT[Device Port]
    end

    USER[用户请求] --> AGENT
    AGENT --> PLUGINS
    PLUGINS --> PLANNER & RISK & DEVICE & SCENE & MEMORY
    AGENT --> TOOLS
    TOOLS --> HOOKS

    PLANNER & RISK & DEVICE & SCENE & MEMORY --> LLM
    PLANNER & RISK --> MEM_PORT
    DEVICE --> DEV_PORT
    SCENE --> MEM_PORT
    MEMORY --> MEM_PORT

    DEVICE --> TASK

    style AGENT fill:#4CAF50
    style PLUGINS fill:#FF9800
    style HOOKS fill:#2196F3
```

### 1.2 AgentPlugin接口（契约）

```python
# modules/control_agent/application/multi_agent/composable.py
from abc import ABC, abstractmethod
from typing import List, Dict, Any, Optional

class AgentPlugin(ABC):
    """Agent插件基类 - 定义标准接口"""

    @property
    @abstractmethod
    def name(self) -> str:
        """插件名称（用于日志与追踪）"""
        pass

    @property
    @abstractmethod
    def description(self) -> str:
        """插件功能描述（用于系统提示）"""
        pass

    @abstractmethod
    async def get_tools(self) -> List[Dict]:
        """
        提供工具列表（OpenAI Function Calling格式）

        Returns:
            工具定义列表，每个工具包含：
            - type: "function"
            - function:
              - name: 工具名称
              - description: 功能描述
              - parameters: JSON Schema参数定义
        """
        pass

    async def on_llm_request(self, messages: List[Dict]) -> List[Dict]:
        """
        LLM请求前钩子（可修改消息）

        用途：
        - 注入上下文（如检索记忆片段）
        - 添加插件专有的系统指示
        - 过滤敏感信息

        Args:
            messages: 原始消息列表

        Returns:
            修改后的消息列表
        """
        return messages

    async def on_llm_response(self, response: Dict) -> Dict:
        """
        LLM响应后钩子（可修改响应）

        用途：
        - 后处理模型输出（如格式化）
        - 添加元数据（如执行耗时）
        - 触发副作用（如记录日志）

        Args:
            response: LLM原始响应

        Returns:
            修改后的响应
        """
        return response

    async def on_tool_call(self, tool_name: str, args: Dict) -> Optional[Dict]:
        """
        工具调用钩子（可拦截并直接返回结果）

        用途：
        - 实现工具逻辑
        - 参数校验与转换
        - 权限检查

        Args:
            tool_name: 工具名称
            args: 工具参数

        Returns:
            如果返回非None，表示拦截成功，结果将直接返回给LLM
            如果返回None，表示不处理此工具
        """
        return None

    async def on_error(self, error: Exception, context: Dict) -> Optional[Dict]:
        """
        错误处理钩子

        用途：
        - 自定义错误恢复逻辑
        - 错误转换与包装
        - 触发告警

        Args:
            error: 原始异常
            context: 错误上下文（tool_name、args等）

        Returns:
            如果返回非None，表示错误已恢复，返回替代结果
            如果返回None，表示错误继续向上抛出
        """
        return None

    async def initialize(self):
        """
        插件初始化钩子

        用途：
        - 加载配置
        - 建立连接（如数据库）
        - 预热缓存
        """
        pass

    async def cleanup(self):
        """
        插件清理钩子

        用途：
        - 关闭连接
        - 释放资源
        - 保存状态
        """
        pass
```

### 1.3 ComposableAgent核心实现

```python
# modules/control_agent/application/multi_agent/composable.py
import asyncio
from typing import List, Dict, Any, Optional, AsyncIterator
from datetime import datetime, timezone
import structlog

logger = structlog.get_logger()

class ComposableAgent:
    """可组合Agent - 插件化多专家协作引擎"""

    def __init__(
        self,
        plugins: List[AgentPlugin],
        llm_client: "LLMClient",
        memory_port: "MemoryPort",
        task_client: "TaskClient",
        max_iterations: int = 10
    ):
        self.plugins = plugins
        self.llm_client = llm_client
        self.memory_port = memory_port
        self.task_client = task_client
        self.max_iterations = max_iterations

        # 工具注册表：{tool_name: (plugin, tool_def)}
        self.tools: Dict[str, tuple[AgentPlugin, Dict]] = {}

        # 执行追踪
        self.trace_id = None
        self.iteration_count = 0

    async def initialize(self):
        """初始化所有插件并收集工具"""
        logger.info("composable_agent_initializing", plugin_count=len(self.plugins))

        for plugin in self.plugins:
            # 初始化插件
            await plugin.initialize()

            # 收集工具
            tools = await plugin.get_tools()
            for tool in tools:
                tool_name = tool["function"]["name"]

                if tool_name in self.tools:
                    logger.warning(
                        "tool_name_conflict",
                        tool_name=tool_name,
                        existing_plugin=self.tools[tool_name][0].name,
                        new_plugin=plugin.name
                    )
                    continue

                self.tools[tool_name] = (plugin, tool)
                logger.debug(
                    "tool_registered",
                    tool_name=tool_name,
                    plugin=plugin.name
                )

        logger.info(
            "composable_agent_initialized",
            plugin_count=len(self.plugins),
            tool_count=len(self.tools)
        )

    async def run(
        self,
        user_input: str,
        context: Dict[str, Any],
        stream: bool = False,
        trace_id: Optional[str] = None
    ) -> Dict | AsyncIterator[Dict]:
        """
        执行多Agent协作

        Args:
            user_input: 用户输入
            context: 上下文（device_states, user_preferences等）
            stream: 是否流式返回
            trace_id: 追踪ID（用于日志关联）

        Returns:
            执行结果（流式或一次性）
        """
        self.trace_id = trace_id or f"run-{datetime.now(timezone.utc).timestamp()}"
        self.iteration_count = 0

        logger.info(
            "composable_agent_run_start",
            trace_id=self.trace_id,
            user_input=user_input[:100],
            context_keys=list(context.keys())
        )

        # 构建初始消息
        messages = [
            {"role": "system", "content": await self._build_system_prompt()},
            {"role": "user", "content": user_input}
        ]

        # 执行循环
        try:
            result = await self._run_loop(messages, context)

            logger.info(
                "composable_agent_run_complete",
                trace_id=self.trace_id,
                iterations=self.iteration_count,
                success=True
            )

            return result

        except Exception as e:
            logger.error(
                "composable_agent_run_failed",
                trace_id=self.trace_id,
                error=str(e),
                iterations=self.iteration_count
            )
            raise

    async def _run_loop(
        self,
        messages: List[Dict],
        context: Dict[str, Any]
    ) -> Dict:
        """Agent执行循环（ReAct模式）"""

        while self.iteration_count < self.max_iterations:
            self.iteration_count += 1

            logger.debug(
                "agent_iteration_start",
                trace_id=self.trace_id,
                iteration=self.iteration_count,
                message_count=len(messages)
            )

            # === 第一步：所有插件的 on_llm_request 钩子 ===
            for plugin in self.plugins:
                try:
                    messages = await plugin.on_llm_request(messages)
                except Exception as e:
                    logger.warning(
                        "plugin_llm_request_hook_failed",
                        plugin=plugin.name,
                        error=str(e)
                    )

            # === 第二步：LLM推理 ===
            response = await self.llm_client.chat(
                messages=messages,
                tools=list(t[1] for t in self.tools.values())
            )

            # === 第三步：所有插件的 on_llm_response 钩子 ===
            for plugin in self.plugins:
                try:
                    response = await plugin.on_llm_response(response)
                except Exception as e:
                    logger.warning(
                        "plugin_llm_response_hook_failed",
                        plugin=plugin.name,
                        error=str(e)
                    )

            # === 第四步：处理Tool Calls ===
            if not response.get("tool_calls"):
                # 没有工具调用，直接返回最终答案
                return response

            # 执行工具调用
            tool_results = await self._execute_tool_calls(
                response["tool_calls"],
                context
            )

            # === 第五步：将结果追加到消息历史 ===
            messages.append(response)
            for result in tool_results:
                messages.append({
                    "role": "tool",
                    "tool_call_id": result["tool_call_id"],
                    "content": str(result["result"])
                })

            # 继续下一轮迭代

        # 达到最大迭代次数
        logger.warning(
            "agent_max_iterations_reached",
            trace_id=self.trace_id,
            max_iterations=self.max_iterations
        )

        return {
            "error": "max_iterations_reached",
            "iterations": self.iteration_count,
            "partial_result": messages[-1] if messages else None
        }

    async def _execute_tool_calls(
        self,
        tool_calls: List[Dict],
        context: Dict[str, Any]
    ) -> List[Dict]:
        """
        并发执行工具调用

        Args:
            tool_calls: LLM返回的工具调用列表
            context: 上下文

        Returns:
            工具执行结果列表
        """
        tasks = []

        for call in tool_calls:
            tool_name = call["function"]["name"]
            tool_call_id = call["id"]
            args = call["function"]["arguments"]

            logger.debug(
                "tool_call_dispatch",
                trace_id=self.trace_id,
                tool_name=tool_name,
                tool_call_id=tool_call_id,
                args=args
            )

            # 查找对应的插件
            if tool_name not in self.tools:
                tasks.append(
                    self._handle_unknown_tool(tool_call_id, tool_name)
                )
                continue

            plugin, tool_def = self.tools[tool_name]

            # 执行工具
            tasks.append(
                self._execute_single_tool(
                    tool_call_id=tool_call_id,
                    tool_name=tool_name,
                    args=args,
                    plugin=plugin,
                    context=context
                )
            )

        # 并发执行所有工具
        return await asyncio.gather(*tasks, return_exceptions=True)

    async def _execute_single_tool(
        self,
        tool_call_id: str,
        tool_name: str,
        args: Dict,
        plugin: AgentPlugin,
        context: Dict[str, Any]
    ) -> Dict:
        """
        执行单个工具（带错误处理）

        Args:
            tool_call_id: 工具调用ID
            tool_name: 工具名称
            args: 工具参数
            plugin: 负责此工具的插件
            context: 上下文

        Returns:
            工具执行结果
        """
        start_time = datetime.now(timezone.utc)

        try:
            # === 插件的 on_tool_call 钩子 ===
            result = await plugin.on_tool_call(tool_name, args)

            if result is None:
                raise ValueError(f"Plugin {plugin.name} returned None for tool {tool_name}")

            duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)

            logger.info(
                "tool_execution_success",
                trace_id=self.trace_id,
                tool_name=tool_name,
                plugin=plugin.name,
                duration_ms=duration_ms
            )

            return {
                "tool_call_id": tool_call_id,
                "result": result,
                "execution_time_ms": duration_ms
            }

        except Exception as e:
            duration_ms = int((datetime.now(timezone.utc) - start_time).total_seconds() * 1000)

            logger.error(
                "tool_execution_failed",
                trace_id=self.trace_id,
                tool_name=tool_name,
                plugin=plugin.name,
                error=str(e),
                duration_ms=duration_ms
            )

            # === 插件的 on_error 钩子 ===
            recovery_result = await plugin.on_error(e, {
                "tool_name": tool_name,
                "args": args,
                "context": context
            })

            if recovery_result is not None:
                logger.info(
                    "tool_error_recovered",
                    trace_id=self.trace_id,
                    tool_name=tool_name,
                    plugin=plugin.name
                )
                return {
                    "tool_call_id": tool_call_id,
                    "result": recovery_result,
                    "execution_time_ms": duration_ms,
                    "recovered_from_error": True
                }

            # 错误无法恢复，返回错误信息
            return {
                "tool_call_id": tool_call_id,
                "result": {"error": str(e)},
                "execution_time_ms": duration_ms,
                "status": "failed"
            }

    async def _handle_unknown_tool(
        self,
        tool_call_id: str,
        tool_name: str
    ) -> Dict:
        """处理未知工具调用"""
        logger.warning(
            "unknown_tool_called",
            trace_id=self.trace_id,
            tool_name=tool_name
        )

        return {
            "tool_call_id": tool_call_id,
            "result": {
                "error": f"Unknown tool: {tool_name}",
                "available_tools": list(self.tools.keys())
            },
            "status": "failed"
        }

    async def _build_system_prompt(self) -> str:
        """
        构建系统提示（合并所有插件）

        Returns:
            统一的系统提示
        """
        prompt_parts = [
            "你是MOYAN智能控制系统的核心决策引擎，具备多个专业领域的协作能力。\n",
            "你可以调用以下专家工具来完成用户请求：\n"
        ]

        for plugin in self.plugins:
            prompt_parts.append(f"\n## {plugin.name}")
            prompt_parts.append(f"功能：{plugin.description}")

            tools = await plugin.get_tools()
            tool_names = [t["function"]["name"] for t in tools]
            prompt_parts.append(f"工具：{', '.join(tool_names)}\n")

        prompt_parts.append("\n重要规则：")
        prompt_parts.append("1. 只调用必要的工具，避免冗余")
        prompt_parts.append("2. 高风险操作必须先调用risk_agent评估")
        prompt_parts.append("3. 优先利用记忆中的用户偏好")
        prompt_parts.append("4. 执行前生成清晰的计划")

        return "\n".join(prompt_parts)

    async def cleanup(self):
        """清理所有插件资源"""
        logger.info("composable_agent_cleanup_start", plugin_count=len(self.plugins))

        for plugin in self.plugins:
            try:
                await plugin.cleanup()
            except Exception as e:
                logger.warning(
                    "plugin_cleanup_failed",
                    plugin=plugin.name,
                    error=str(e)
                )

        logger.info("composable_agent_cleanup_complete")
```

---

## 二、专家插件开发实战

### 2.1 PlannerAgent插件（完整实现）

```python
# modules/control_agent/plugins/planner_plugin.py
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
import uuid
from modules.control_agent.application.multi_agent.composable import AgentPlugin
from modules.memory.ports.memory_port import MemoryPort

@dataclass
class Action:
    """执行动作"""
    id: str
    target: str  # 设备ID或服务名
    operation: str  # 操作名称
    args: Dict[str, Any]  # 操作参数
    risk_level: str  # low|medium|high|critical
    timeout_ms: int = 5000
    critical: bool = False  # 是否为关键动作（失败则终止整个计划）

@dataclass
class ExecutionPlan:
    """执行计划"""
    plan_id: str
    actions: List[Action]
    execution_order: List[List[str]]  # DAG的拓扑排序（每层可并行）
    estimated_duration_ms: int
    metadata: Dict[str, Any]

class PlannerAgentPlugin(AgentPlugin):
    """计划生成专家插件"""

    def __init__(self, memory_port: MemoryPort):
        self.memory_port = memory_port

    @property
    def name(self) -> str:
        return "计划生成专家"

    @property
    def description(self) -> str:
        return "根据用户意图生成设备控制的执行计划，包含动作分解、依赖分析、风险标注"

    async def get_tools(self) -> List[Dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "generate_execution_plan",
                    "description": "生成设备控制的执行计划（含DAG依赖关系）",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "intent": {
                                "type": "string",
                                "description": "用户意图的自然语言描述"
                            },
                            "context": {
                                "type": "object",
                                "description": "上下文信息（设备状态、用户偏好等）"
                            }
                        },
                        "required": ["intent"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "update_plan",
                    "description": "根据执行结果或用户反馈更新计划",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "plan_id": {"type": "string"},
                            "updates": {
                                "type": "object",
                                "description": "更新内容（修改/删除/新增动作）"
                            }
                        },
                        "required": ["plan_id", "updates"]
                    }
                }
            }
        ]

    async def on_tool_call(self, tool_name: str, args: Dict) -> Optional[Dict]:
        if tool_name == "generate_execution_plan":
            plan = await self._generate_plan(
                args["intent"],
                args.get("context", {})
            )
            return {
                "tool": tool_name,
                "result": plan.__dict__
            }

        elif tool_name == "update_plan":
            # 更新计划逻辑（略）
            return {
                "tool": tool_name,
                "result": {"status": "updated"}
            }

        return None

    async def _generate_plan(
        self,
        intent: str,
        context: Dict[str, Any]
    ) -> ExecutionPlan:
        """
        实际计划生成逻辑

        步骤：
        1. 实体提取（NER）
        2. 设备映射
        3. 动作推理
        4. 依赖分析（构建DAG）
        5. 拓扑排序
        """
        # Step 1: 实体提取
        entities = self._extract_entities(intent)

        # Step 2: 设备映射（从实体到设备ID）
        device_states = context.get("device_states", {})
        devices = await self._map_to_devices(entities, device_states)

        # Step 3: 动作推理
        actions = await self._infer_actions(intent, devices, context)

        # Step 4: 依赖分析
        dag = self._build_dag(actions)

        # Step 5: 拓扑排序
        execution_order = self._topological_sort(dag)

        # 估算总耗时
        estimated_duration = sum(
            max(a.timeout_ms for a in layer_actions)
            for layer_actions in execution_order
        )

        return ExecutionPlan(
            plan_id=str(uuid.uuid4()),
            actions=actions,
            execution_order=[[a.id for a in layer] for layer in execution_order],
            estimated_duration_ms=estimated_duration,
            metadata={
                "intent": intent,
                "entity_count": len(entities),
                "device_count": len(devices)
            }
        )

    def _extract_entities(self, intent: str) -> List[Dict]:
        """
        实体提取（NER）

        可选实现：
        1. 基于规则的关键词匹配
        2. 调用NER模型（如spaCy、BERT-NER）
        3. 利用LLM Few-shot提取
        """
        # 示例：简单关键词匹配
        entities = []

        keywords_map = {
            "灯光": {"type": "device", "category": "light"},
            "空调": {"type": "device", "category": "air_conditioner"},
            "音乐": {"type": "service", "category": "media"},
            "报警": {"type": "device", "category": "security"},
            "客厅": {"type": "location", "value": "living_room"},
            "卧室": {"type": "location", "value": "bedroom"}
        }

        for keyword, entity_info in keywords_map.items():
            if keyword in intent:
                entities.append(entity_info)

        return entities

    async def _map_to_devices(
        self,
        entities: List[Dict],
        device_states: Dict[str, Any]
    ) -> List[str]:
        """
        设备映射（实体 → 设备ID）

        策略：
        1. 精确匹配（如"客厅灯"）
        2. 模糊匹配（如"灯" → 所有light设备）
        3. 上下文推断（如"关灯" → 当前打开的灯）
        """
        devices = []

        for entity in entities:
            if entity["type"] == "device":
                # 查找匹配的设备
                matched = [
                    device_id
                    for device_id, state in device_states.items()
                    if state.get("category") == entity["category"]
                ]
                devices.extend(matched)

        return list(set(devices))  # 去重

    async def _infer_actions(
        self,
        intent: str,
        devices: List[str],
        context: Dict[str, Any]
    ) -> List[Action]:
        """
        动作推理（意图 → 具体操作）

        策略：
        1. 关键词映射（如"关灯" → turn_off）
        2. 上下文推断（如"睡眠模式" → 温度26度）
        3. 用户偏好（从Memory检索历史习惯）
        """
        actions = []

        # 示例：基于关键词的简单推理
        if "关灯" in intent or "关闭灯光" in intent:
            for device_id in devices:
                actions.append(Action(
                    id=f"action-{uuid.uuid4()}",
                    target=device_id,
                    operation="turn_off",
                    args={},
                    risk_level="low",
                    timeout_ms=2000
                ))

        elif "睡眠模式" in intent or "晚安模式" in intent:
            # 复杂场景：多个动作
            actions.extend([
                Action(
                    id=f"action-{uuid.uuid4()}",
                    target="living_room_light",
                    operation="turn_off",
                    args={},
                    risk_level="low",
                    timeout_ms=2000
                ),
                Action(
                    id=f"action-{uuid.uuid4()}",
                    target="bedroom_ac",
                    operation="set_mode",
                    args={"mode": "sleep", "temperature": 26},
                    risk_level="low",
                    timeout_ms=3000
                ),
                Action(
                    id=f"action-{uuid.uuid4()}",
                    target="music_player",
                    operation="play_playlist",
                    args={"playlist": "sleep_music"},
                    risk_level="low",
                    timeout_ms=5000
                ),
                Action(
                    id=f"action-{uuid.uuid4()}",
                    target="front_door_alarm",
                    operation="enable",
                    args={},
                    risk_level="high",  # 安防设备高风险
                    timeout_ms=10000,
                    critical=True  # 关键动作
                )
            ])

        return actions

    def _build_dag(self, actions: List[Action]) -> Dict[str, List[str]]:
        """
        构建动作DAG（依赖关系图）

        依赖规则：
        1. 安防设备必须在所有其他动作之后
        2. 关灯必须在空调设置之后（避免看不见）
        3. 音乐播放独立（可并行）

        Returns:
            {action_id: [dependent_action_ids]}
        """
        dag = {action.id: [] for action in actions}

        # 提取安防动作
        security_actions = [a for a in actions if "alarm" in a.target or "lock" in a.target]
        other_actions = [a for a in actions if a not in security_actions]

        # 安防动作依赖所有其他动作
        for security_action in security_actions:
            dag[security_action.id] = [a.id for a in other_actions]

        return dag

    def _topological_sort(
        self,
        dag: Dict[str, List[str]]
    ) -> List[List[Action]]:
        """
        拓扑排序（得到执行层级）

        Returns:
            [[Layer0_Actions], [Layer1_Actions], ...]
            每层内的动作可并行执行
        """
        # 计算入度
        in_degree = {node: 0 for node in dag}
        for node, deps in dag.items():
            for dep in deps:
                in_degree[node] += 1

        # BFS分层
        layers = []
        remaining = set(dag.keys())

        while remaining:
            # 找出入度为0的节点（当前层）
            current_layer = [
                node for node in remaining
                if in_degree[node] == 0
            ]

            if not current_layer:
                raise ValueError("Circular dependency detected in DAG")

            layers.append(current_layer)

            # 移除当前层并更新入度
            for node in current_layer:
                remaining.remove(node)
                for other_node in remaining:
                    if node in dag.get(other_node, []):
                        in_degree[other_node] -= 1

        # 将node_id映射回Action对象
        # （此处省略，实际需要维护id→action映射）

        return layers
```

### 2.2 RiskAgent插件（完整实现）

```python
# modules/control_agent/plugins/risk_plugin.py
from typing import List, Dict, Any, Optional
from datetime import datetime
from modules.control_agent.application.multi_agent.composable import AgentPlugin

@dataclass
class RiskFactor:
    """风险因素"""
    type: str  # high_risk_action|security_device|unusual_time|...
    severity: str  # low|medium|high|critical
    description: str
    mitigation: Optional[str] = None

@dataclass
class RiskAssessment:
    """风险评估结果"""
    level: str  # low|medium|high|critical
    factors: List[RiskFactor]
    requires_confirmation: bool
    mitigation_suggestions: List[str]

class RiskAgentPlugin(AgentPlugin):
    """风险评估专家插件"""

    @property
    def name(self) -> str:
        return "风险评估专家"

    @property
    def description(self) -> str:
        return "评估执行计划的潜在风险，识别安防设备、异常时段、高风险操作"

    async def get_tools(self) -> List[Dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "assess_risk",
                    "description": "评估执行计划的风险等级",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "plan": {
                                "type": "object",
                                "description": "执行计划（含actions列表）"
                            },
                            "context": {
                                "type": "object",
                                "description": "上下文（当前时间、用户历史等）"
                            }
                        },
                        "required": ["plan"]
                    }
                }
            }
        ]

    async def on_tool_call(self, tool_name: str, args: Dict) -> Optional[Dict]:
        if tool_name == "assess_risk":
            assessment = await self._assess_risk(
                args["plan"],
                args.get("context", {})
            )
            return {
                "tool": tool_name,
                "result": assessment.__dict__
            }

        return None

    async def _assess_risk(
        self,
        plan: Dict[str, Any],
        context: Dict[str, Any]
    ) -> RiskAssessment:
        """
        风险评估逻辑

        评估维度：
        1. 动作固有风险（action.risk_level）
        2. 设备类型风险（安防设备）
        3. 时间风险（深夜/凌晨操作）
        4. 频次风险（短时间内重复操作）
        5. 组合风险（多个高风险动作组合）
        """
        risk_factors = []

        actions = plan.get("actions", [])

        # === 1. 动作级别风险 ===
        for action in actions:
            if action.get("risk_level") == "high":
                risk_factors.append(RiskFactor(
                    type="high_risk_action",
                    severity="high",
                    description=f"高风险动作: {action['operation']} on {action['target']}"
                ))

            elif action.get("risk_level") == "critical":
                risk_factors.append(RiskFactor(
                    type="critical_action",
                    severity="critical",
                    description=f"极高风险动作: {action['operation']} on {action['target']}"
                ))

        # === 2. 设备类型风险 ===
        security_devices = ["lock", "alarm", "camera", "door", "safe"]
        for action in actions:
            target = action.get("target", "").lower()
            if any(sec_dev in target for sec_dev in security_devices):
                risk_factors.append(RiskFactor(
                    type="security_device",
                    severity="high",
                    description=f"安防设备操作: {action['target']}",
                    mitigation="建议启用二次确认"
                ))

        # === 3. 时间风险 ===
        hour = datetime.now().hour
        if hour < 6 or hour > 23:
            risk_factors.append(RiskFactor(
                type="unusual_time",
                severity="medium",
                description=f"非常规时段操作: {hour}时",
                mitigation="建议验证用户身份"
            ))

        # === 4. 频次风险（需要上下文历史）===
        recent_ops = context.get("recent_operations", [])
        if len(recent_ops) > 10:  # 5分钟内超过10次操作
            risk_factors.append(RiskFactor(
                type="high_frequency",
                severity="medium",
                description="短时间内频繁操作",
                mitigation="建议降低操作频率或合并动作"
            ))

        # === 5. 组合风险 ===
        high_risk_count = sum(
            1 for a in actions
            if a.get("risk_level") in ["high", "critical"]
        )
        if high_risk_count >= 3:
            risk_factors.append(RiskFactor(
                type="combined_risk",
                severity="high",
                description=f"多个高风险动作组合（{high_risk_count}个）",
                mitigation="建议分批执行"
            ))

        # === 计算总体风险等级 ===
        overall_level = self._calculate_overall_risk(risk_factors)

        # === 生成缓解建议 ===
        mitigations = [
            factor.mitigation
            for factor in risk_factors
            if factor.mitigation
        ]

        return RiskAssessment(
            level=overall_level,
            factors=risk_factors,
            requires_confirmation=overall_level in ["high", "critical"],
            mitigation_suggestions=mitigations
        )

    def _calculate_overall_risk(self, factors: List[RiskFactor]) -> str:
        """
        计算总体风险等级

        规则：
        - 任意critical因素 → critical
        - ≥2个high因素 → high
        - ≥1个high因素 → high
        - ≥3个medium因素 → medium
        - 其他 → low
        """
        if not factors:
            return "low"

        severity_counts = {"low": 0, "medium": 0, "high": 0, "critical": 0}
        for factor in factors:
            severity_counts[factor.severity] += 1

        if severity_counts["critical"] > 0:
            return "critical"
        elif severity_counts["high"] >= 2:
            return "high"
        elif severity_counts["high"] >= 1:
            return "high"
        elif severity_counts["medium"] >= 3:
            return "medium"
        else:
            return "low"
```

### 2.3 MemoryAgent插件（完整实现）

```python
# modules/control_agent/plugins/memory_plugin.py
from typing import List, Dict, Any, Optional
from modules.control_agent.application.multi_agent.composable import AgentPlugin
from modules.memory.ports.memory_port import MemoryPort
from modules.memory.contracts.memory_models import MemoryEntry, SearchFilters

class MemoryAgentPlugin(AgentPlugin):
    """记忆管理专家插件"""

    def __init__(self, memory_port: MemoryPort):
        self.memory_port = memory_port

    @property
    def name(self) -> str:
        return "记忆管理专家"

    @property
    def description(self) -> str:
        return "检索用户历史偏好、设备使用习惯、场景模板；记录执行结果"

    async def get_tools(self) -> List[Dict]:
        return [
            {
                "type": "function",
                "function": {
                    "name": "search_user_preferences",
                    "description": "检索用户的历史偏好和习惯",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string", "description": "搜索查询"},
                            "topk": {"type": "integer", "default": 5}
                        },
                        "required": ["query"]
                    }
                }
            },
            {
                "type": "function",
                "function": {
                    "name": "save_execution_result",
                    "description": "保存执行结果到记忆系统",
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "plan": {"type": "object"},
                            "results": {"type": "array"},
                            "user_feedback": {"type": "string"}
                        },
                        "required": ["plan", "results"]
                    }
                }
            }
        ]

    async def on_tool_call(self, tool_name: str, args: Dict) -> Optional[Dict]:
        if tool_name == "search_user_preferences":
            results = await self._search_preferences(
                args["query"],
                args.get("topk", 5)
            )
            return {
                "tool": tool_name,
                "result": results
            }

        elif tool_name == "save_execution_result":
            version = await self._save_result(
                args["plan"],
                args["results"],
                args.get("user_feedback")
            )
            return {
                "tool": tool_name,
                "result": {"version": version}
            }

        return None

    async def _search_preferences(
        self,
        query: str,
        topk: int
    ) -> List[Dict]:
        """
        检索用户偏好

        策略：
        1. 向量检索（ANN）- 语义相似度
        2. 图邻域扩展 - 关联偏好
        3. 时间衰减 - 优先最近的偏好
        """
        filters = SearchFilters(
            user_id=["current_user"],  # TODO: 从上下文获取
            memory_domain="preferences",
            importance_range={"gte": 0.6},
            time_range={"gte": "30d"}  # 最近30天
        )

        result = await self.memory_port.search(
            query=query,
            topk=topk,
            filters=filters,
            expand_graph=True,
            threshold=0.7
        )

        return [
            {
                "content": hit.content,
                "score": hit.score,
                "metadata": hit.metadata
            }
            for hit in result.hits
        ]

    async def _save_result(
        self,
        plan: Dict,
        results: List[Dict],
        user_feedback: Optional[str]
    ) -> str:
        """
        保存执行结果到记忆系统

        存储内容：
        1. 情节记忆：具体执行过程
        2. 语义记忆：提炼的偏好模式
        """
        entries = []

        # === 情节记忆 ===
        entries.append(MemoryEntry(
            kind="episodic",
            modality="structured",
            content={
                "plan_id": plan["plan_id"],
                "actions": plan["actions"],
                "results": results,
                "user_feedback": user_feedback,
                "success": all(r["status"] == "success" for r in results)
            },
            metadata={
                "user_id": ["current_user"],
                "memory_domain": "control_history",
                "run_id": "current_session",
                "importance": 0.7,
                "source": "control_agent"
            }
        ))

        # === 语义记忆：提炼偏好 ===
        if self._detect_preference(results, user_feedback):
            pref = self._extract_preference(plan, results, user_feedback)
            entries.append(MemoryEntry(
                kind="semantic",
                modality="text",
                content=pref["description"],
                metadata={
                    "user_id": ["current_user"],
                    "memory_domain": "preferences",
                    "importance": 0.9,
                    "stability": 0.8,
                    "source": "control_agent",
                    "preference_type": pref["type"]
                }
            ))

        # 批量写入
        version = await self.memory_port.write(entries)

        return version

    def _detect_preference(
        self,
        results: List[Dict],
        user_feedback: Optional[str]
    ) -> bool:
        """
        检测是否存在可提炼的偏好

        规则：
        1. 用户给予正面反馈
        2. 执行成功且多次重复
        3. 特定时间段的固定模式
        """
        # 简单示例：用户给予正面反馈
        if user_feedback and any(
            kw in user_feedback.lower()
            for kw in ["好", "喜欢", "满意", "perfect", "great"]
        ):
            return True

        return False

    def _extract_preference(
        self,
        plan: Dict,
        results: List[Dict],
        user_feedback: Optional[str]
    ) -> Dict:
        """
        提炼用户偏好

        Returns:
            {"type": "temperature_preference", "description": "用户偏好26度睡眠模式"}
        """
        # 简单示例：提取空调温度偏好
        for action in plan["actions"]:
            if "ac" in action["target"].lower():
                temp = action["args"].get("temperature")
                if temp:
                    return {
                        "type": "temperature_preference",
                        "description": f"用户偏好{temp}度的空调睡眠模式"
                    }

        return {
            "type": "general_preference",
            "description": f"用户满意执行计划: {plan['plan_id']}"
        }
```

---

## 三、真实场景案例

### 3.1 场景1：晚安模式（多Agent协作）

```python
# 场景描述
user_request = """
晚安模式：
1. 关闭所有灯光
2. 空调设为睡眠模式（26度）
3. 播放助眠音乐
4. 启用防盗报警
"""

# === ComposableAgent自动协作流程 ===

# 第1轮：生成计划
# LLM调用: generate_execution_plan
planner_response = {
    "plan_id": "plan-晚安-20250924",
    "actions": [
        {"id": "a1", "target": "living_room_light", "operation": "turn_off", "risk_level": "low"},
        {"id": "a2", "target": "bedroom_ac", "operation": "set_mode", "args": {"mode": "sleep", "temp": 26}, "risk_level": "low"},
        {"id": "a3", "target": "music_player", "operation": "play_playlist", "args": {"playlist": "sleep"}, "risk_level": "low"},
        {"id": "a4", "target": "front_door_alarm", "operation": "enable", "args": {}, "risk_level": "high"}
    ],
    "execution_order": [
        ["a1", "a2", "a3"],  # Layer 0: 灯光、空调、音乐并行
        ["a4"]  # Layer 1: 报警最后（依赖前3个）
    ]
}

# 第2轮：风险评估
# LLM调用: assess_risk
risk_response = {
    "level": "high",
    "factors": [
        {
            "type": "security_device",
            "severity": "high",
            "description": "安防设备操作: front_door_alarm"
        },
        {
            "type": "unusual_time",
            "severity": "medium",
            "description": "非常规时段操作: 23时"
        }
    ],
    "requires_confirmation": True,
    "mitigation_suggestions": ["建议启用二次确认"]
}

# 第3轮（并行）：检索用户偏好
# LLM调用: search_user_preferences
memory_response = {
    "preferences": [
        {"content": "用户偏好26度睡眠模式", "score": 0.92},
        {"content": "用户习惯23点启用晚安模式", "score": 0.88}
    ]
}

# 第4轮：请求用户确认（由于high risk）
confirmation_request = {
    "type": "confirmation_required",
    "message": "检测到高风险操作：启用防盗报警。是否继续？",
    "plan_summary": "将关闭灯光、设置空调26度、播放助眠音乐、启用报警",
    "risk_level": "high"
}

# 用户确认后...
user_confirms = True

# 第5轮：执行设备控制
# LLM调用: control_device (4次，其中3次并行)
device_responses = [
    {"tool_call_id": "tc1", "result": {"status": "success", "target": "living_room_light"}},
    {"tool_call_id": "tc2", "result": {"status": "success", "target": "bedroom_ac"}},
    {"tool_call_id": "tc3", "result": {"status": "success", "target": "music_player"}},
    {"tool_call_id": "tc4", "result": {"status": "success", "target": "front_door_alarm"}}
]

# 第6轮：保存执行结果
# LLM调用: save_execution_result
memory_write_response = {
    "version": "v-20250924-233000",
    "entries_written": 2  # 1情节记忆 + 1语义偏好
}

# 最终响应
final_response = {
    "content": "已完成晚安模式设置：\n✅ 关闭客厅灯光\n✅ 空调已设为26度睡眠模式\n✅ 正在播放助眠音乐\n✅ 前门报警已启用\n\n执行计划ID: plan-晚安-20250924",
    "execution_time_ms": 5234,
    "actions_executed": 4
}
```

### 3.2 场景2：异常处理与错误恢复

```python
# 场景：设备控制失败，MemoryAgent自动记录故障

# 第1轮：执行设备控制
# LLM调用: control_device
# DeviceAgent.on_tool_call 执行，但设备离线
device_error_response = {
    "tool_call_id": "tc1",
    "result": {"error": "Device offline: bedroom_ac"},
    "status": "failed",
    "execution_time_ms": 1234
}

# DeviceAgent的on_error钩子被触发
class DeviceAgentPlugin(AgentPlugin):
    async def on_error(self, error: Exception, context: Dict) -> Optional[Dict]:
        """错误恢复逻辑"""

        # 检查是否为设备离线错误
        if "offline" in str(error).lower():
            # 尝试替代设备
            alt_device = await self._find_alternative_device(
                context["args"]["target"]
            )

            if alt_device:
                logger.info(
                    "device_fallback",
                    original=context["args"]["target"],
                    alternative=alt_device
                )

                # 返回替代设备的执行结果
                return await self.device_port.execute(Action(
                    target=alt_device,
                    name=context["args"]["operation"],
                    args=context["args"]["args"],
                    risk_level="low"
                ))

        # 无法恢复，返回None让错误继续抛出
        return None

# 第2轮：LLM收到错误信息，重新规划
# LLM调用: update_plan
planner_update_response = {
    "plan_id": "plan-晚安-20250924",
    "updates": {
        "removed_actions": ["a2"],  # 移除故障的空调动作
        "added_actions": []
    },
    "new_execution_order": [["a1", "a3"], ["a4"]]
}

# 第3轮：MemoryAgent记录故障
# LLM调用: save_execution_result
memory_write_response = {
    "version": "v-20250924-233100",
    "entries_written": 1,
    "failure_recorded": {
        "device": "bedroom_ac",
        "error": "offline",
        "timestamp": "2025-09-24T23:31:00Z"
    }
}
```

---

## 四、插件间协作模式

### 4.1 流水线模式（Pipeline）

```python
# 模式：PlannerAgent → RiskAgent → DeviceAgent
# 适用：简单的线性流程

async def pipeline_mode_example():
    """
    流程：
    1. Planner生成计划
    2. Risk评估风险
    3. Device执行（如果低风险）
    """

    # ComposableAgent自动编排
    agent = ComposableAgent(
        plugins=[
            PlannerAgentPlugin(memory_port),
            RiskAgentPlugin(),
            DeviceAgentPlugin(device_port)
        ],
        llm_client=llm_client,
        memory_port=memory_port,
        task_client=task_client
    )

    result = await agent.run(
        "把客厅灯调亮一些",
        context={"device_states": {...}}
    )

    # 内部流程（LLM自动选择工具调用顺序）：
    # 1. generate_execution_plan → plan
    # 2. assess_risk(plan) → risk_assessment
    # 3. control_device(plan.actions[0]) → result
```

### 4.2 并行模式（Parallel）

```python
# 模式：多个Agent并行执行，结果合并
# 适用：独立的子任务

async def parallel_mode_example():
    """
    流程：
    1. Planner生成计划
    2. Risk评估 + Memory检索 并行执行
    3. 合并结果后执行Device
    """

    # ComposableAgent内部实现（_execute_tool_calls）
    # 自动并发执行所有工具调用

    tasks = []
    for call in tool_calls:
        # 每个工具调用创建一个asyncio任务
        tasks.append(
            asyncio.create_task(
                self._execute_single_tool(...)
            )
        )

    # 并发执行所有任务
    results = await asyncio.gather(*tasks)

    # 示例：同时评估风险和检索偏好
    # LLM可能生成以下tool_calls:
    tool_calls = [
        {"function": {"name": "assess_risk", "arguments": {...}}},
        {"function": {"name": "search_user_preferences", "arguments": {...}}}
    ]

    # ComposableAgent自动并发执行这两个工具
```

### 4.3 条件分支模式（Conditional）

```python
# 模式：根据条件选择不同的Agent路径
# 适用：高风险vs低风险的差异化处理

async def conditional_mode_example():
    """
    流程：
    1. Planner生成计划
    2. Risk评估风险
    3a. 如果high risk → 请求确认 → 执行
    3b. 如果low risk → 直接执行
    """

    # LLM通过工具调用结果自动判断分支

    # 第1轮：生成计划
    plan = await planner.generate_execution_plan(...)

    # 第2轮：评估风险
    risk = await risk_agent.assess_risk(plan)

    # 第3轮：LLM根据risk.requires_confirmation选择路径
    if risk["requires_confirmation"]:
        # 高风险路径
        confirmation = await request_user_confirmation(risk)
        if confirmation:
            result = await device_agent.control_device(...)
    else:
        # 低风险路径
        result = await device_agent.control_device(...)
```

### 4.4 循环模式（Loop with Refinement）

```python
# 模式：根据反馈迭代优化
# 适用：需要多次尝试的场景

async def loop_mode_example():
    """
    流程：
    1. Planner生成初始计划
    2. Device执行
    3. 如果失败 → Planner更新计划 → 重新执行
    4. 直到成功或达到最大重试次数
    """

    max_attempts = 3
    attempt = 0

    plan = await planner.generate_execution_plan(...)

    while attempt < max_attempts:
        results = await device_agent.execute_plan(plan)

        if all(r["status"] == "success" for r in results):
            # 成功，退出循环
            break

        # 失败，更新计划
        failed_actions = [r for r in results if r["status"] == "failed"]
        plan = await planner.update_plan(
            plan_id=plan["plan_id"],
            updates={"failures": failed_actions}
        )

        attempt += 1

    # ComposableAgent通过max_iterations自动限制循环次数
```

---

## 五、测试策略

### 5.1 插件单元测试

```python
# modules/control_agent/tests/plugins/test_planner_plugin.py
import pytest
from unittest.mock import AsyncMock, MagicMock
from modules.control_agent.plugins.planner_plugin import PlannerAgentPlugin

@pytest.fixture
def planner_plugin():
    mock_memory_port = AsyncMock()
    return PlannerAgentPlugin(mock_memory_port)

@pytest.mark.asyncio
async def test_generate_plan_simple_intent(planner_plugin):
    """测试：简单意图的计划生成"""

    # 准备输入
    intent = "关闭客厅灯"
    context = {
        "device_states": {
            "living_room_light": {"category": "light", "state": "on"}
        }
    }

    # 执行
    plan = await planner_plugin._generate_plan(intent, context)

    # 验证
    assert len(plan.actions) == 1
    assert plan.actions[0].operation == "turn_off"
    assert plan.actions[0].target == "living_room_light"
    assert plan.actions[0].risk_level == "low"

@pytest.mark.asyncio
async def test_generate_plan_complex_scene(planner_plugin):
    """测试：复杂场景的计划生成（含DAG）"""

    intent = "晚安模式：关灯、空调睡眠模式、启用报警"
    context = {
        "device_states": {
            "living_room_light": {"category": "light"},
            "bedroom_ac": {"category": "air_conditioner"},
            "front_door_alarm": {"category": "security"}
        }
    }

    plan = await planner_plugin._generate_plan(intent, context)

    # 验证动作数量
    assert len(plan.actions) >= 3

    # 验证执行顺序（报警应该在最后一层）
    last_layer = plan.execution_order[-1]
    alarm_action = next(a for a in plan.actions if "alarm" in a.target)
    assert alarm_action.id in last_layer

    # 验证风险标注
    assert alarm_action.risk_level == "high"

@pytest.mark.asyncio
async def test_dag_topological_sort(planner_plugin):
    """测试：DAG拓扑排序正确性"""

    # 构造测试DAG
    actions = [
        Action(id="a1", target="light", operation="off", args={}, risk_level="low"),
        Action(id="a2", target="ac", operation="set", args={}, risk_level="low"),
        Action(id="a3", target="alarm", operation="enable", args={}, risk_level="high")
    ]

    dag = planner_plugin._build_dag(actions)

    # a3应该依赖a1和a2
    assert "a1" in dag["a3"]
    assert "a2" in dag["a3"]

    # 拓扑排序
    layers = planner_plugin._topological_sort(dag)

    # 验证层级
    assert len(layers) == 2
    assert set(layers[0]) == {"a1", "a2"}
    assert layers[1] == ["a3"]
```

### 5.2 插件集成测试

```python
# modules/control_agent/tests/integration/test_multi_agent_collaboration.py
import pytest
from modules.control_agent.application.multi_agent.composable import ComposableAgent
from modules.control_agent.plugins.planner_plugin import PlannerAgentPlugin
from modules.control_agent.plugins.risk_plugin import RiskAgentPlugin
from modules.control_agent.plugins.device_plugin import DeviceAgentPlugin

@pytest.fixture
async def composable_agent(
    mock_memory_port,
    mock_device_port,
    mock_llm_client,
    mock_task_client
):
    agent = ComposableAgent(
        plugins=[
            PlannerAgentPlugin(mock_memory_port),
            RiskAgentPlugin(),
            DeviceAgentPlugin(mock_device_port)
        ],
        llm_client=mock_llm_client,
        memory_port=mock_memory_port,
        task_client=mock_task_client
    )

    await agent.initialize()
    return agent

@pytest.mark.asyncio
async def test_low_risk_direct_execution(composable_agent, mock_llm_client):
    """测试：低风险场景直接执行（无需确认）"""

    # 模拟LLM响应
    mock_llm_client.chat.side_effect = [
        # 第1轮：生成计划
        {
            "tool_calls": [{
                "id": "tc1",
                "function": {
                    "name": "generate_execution_plan",
                    "arguments": {"intent": "关闭客厅灯"}
                }
            }]
        },
        # 第2轮：评估风险
        {
            "tool_calls": [{
                "id": "tc2",
                "function": {
                    "name": "assess_risk",
                    "arguments": {"plan": {...}}
                }
            }]
        },
        # 第3轮：执行设备控制
        {
            "tool_calls": [{
                "id": "tc3",
                "function": {
                    "name": "control_device",
                    "arguments": {"target": "living_room_light", "operation": "turn_off"}
                }
            }]
        },
        # 第4轮：最终响应（无tool_calls）
        {
            "content": "已关闭客厅灯"
        }
    ]

    # 执行
    result = await composable_agent.run(
        "关闭客厅灯",
        context={"device_states": {...}}
    )

    # 验证
    assert result["content"] == "已关闭客厅灯"
    assert composable_agent.iteration_count == 4

@pytest.mark.asyncio
async def test_high_risk_requires_confirmation(composable_agent, mock_llm_client):
    """测试：高风险场景需要用户确认"""

    # 模拟LLM响应
    mock_llm_client.chat.side_effect = [
        # 第1轮：生成计划
        {...},
        # 第2轮：评估风险 → high
        {
            "tool_calls": [{
                "id": "tc2",
                "function": {
                    "name": "assess_risk",
                    "arguments": {"plan": {...}}
                }
            }]
        },
        # 第3轮：LLM识别高风险，返回确认请求（无tool_calls）
        {
            "content": "检测到高风险操作：启用防盗报警。是否继续？",
            "metadata": {"requires_confirmation": True}
        }
    ]

    result = await composable_agent.run(
        "启用防盗报警",
        context={}
    )

    # 验证返回了确认请求
    assert result.get("metadata", {}).get("requires_confirmation") is True
    assert "高风险" in result["content"]
```

### 5.3 端到端场景测试

```python
# modules/control_agent/tests/e2e/test_goodnight_scene.py
import pytest

@pytest.mark.asyncio
@pytest.mark.e2e
async def test_goodnight_mode_full_flow(
    composable_agent,
    mock_memory_port,
    mock_device_port,
    mock_llm_client
):
    """
    端到端测试：晚安模式完整流程

    验证点：
    1. 计划生成正确
    2. 风险评估准确
    3. 用户偏好被检索
    4. 设备并行执行
    5. 执行结果被保存
    """

    # === 准备Mock数据 ===

    # Memory检索返回用户偏好
    mock_memory_port.search.return_value = SearchResult(
        hits=[
            MemoryHit(
                content="用户偏好26度睡眠模式",
                score=0.92,
                metadata={"preference_type": "temperature"}
            )
        ]
    )

    # Device执行成功
    mock_device_port.execute.return_value = DeviceResult(
        status="success",
        data={"state": "off"},
        execution_time_ms=1234
    )

    # === 模拟LLM完整响应序列 ===
    mock_llm_client.chat.side_effect = [
        # 第1轮：生成计划
        {
            "tool_calls": [{
                "id": "tc1",
                "function": {
                    "name": "generate_execution_plan",
                    "arguments": {
                        "intent": "晚安模式：关灯、空调睡眠模式、播放音乐、启用报警"
                    }
                }
            }]
        },

        # 第2轮：并行调用（风险评估 + 偏好检索）
        {
            "tool_calls": [
                {
                    "id": "tc2",
                    "function": {
                        "name": "assess_risk",
                        "arguments": {"plan": {...}}
                    }
                },
                {
                    "id": "tc3",
                    "function": {
                        "name": "search_user_preferences",
                        "arguments": {"query": "睡眠模式空调温度"}
                    }
                }
            ]
        },

        # 第3轮：请求用户确认（高风险）
        {
            "content": "检测到高风险操作：启用防盗报警。计划包含：关灯、26度空调、助眠音乐、报警。是否继续？",
            "metadata": {"requires_confirmation": True}
        }
    ]

    # === 执行Agent ===
    result = await composable_agent.run(
        "晚安模式：关灯、空调睡眠模式、播放音乐、启用报警",
        context={
            "device_states": {
                "living_room_light": {"category": "light", "state": "on"},
                "bedroom_ac": {"category": "air_conditioner"},
                "music_player": {"category": "media"},
                "front_door_alarm": {"category": "security"}
            }
        }
    )

    # === 验证结果 ===

    # 1. 生成了确认请求
    assert result.get("metadata", {}).get("requires_confirmation") is True

    # 2. Memory被正确调用
    mock_memory_port.search.assert_called_once()
    assert mock_memory_port.search.call_args[1]["query"] == "睡眠模式空调温度"

    # 3. 风险评估被触发
    assert composable_agent.iteration_count >= 2

    # 4. 计划包含4个动作
    # （需要从PlannerAgent的调用结果验证，略）
```

---

## 六、最佳实践

### 6.1 插件设计原则

```python
# ✅ 好的插件设计

class GoodAgentPlugin(AgentPlugin):
    """
    特点：
    1. 单一职责：只做一类事情（如风险评估）
    2. 工具数量少：2-5个工具
    3. 明确的输入输出契约
    4. 无副作用的工具（幂等性）
    5. 完善的错误处理
    """

    @property
    def name(self) -> str:
        return "专业且简洁的名称"

    async def get_tools(self) -> List[Dict]:
        return [
            # 工具定义清晰、参数少
            {
                "function": {
                    "name": "clear_tool_name",
                    "description": "简洁明确的功能描述（<50字）",
                    "parameters": {
                        # 参数尽量少，类型明确
                        "type": "object",
                        "properties": {
                            "required_param": {"type": "string"}
                        },
                        "required": ["required_param"]
                    }
                }
            }
        ]

    async def on_tool_call(self, tool_name: str, args: Dict) -> Optional[Dict]:
        # 参数校验
        if not args.get("required_param"):
            raise ValueError("Missing required_param")

        # 执行核心逻辑
        result = await self._execute_core_logic(args)

        # 返回标准化结果
        return {
            "tool": tool_name,
            "result": result,
            "metadata": {"execution_time_ms": ...}
        }


# ❌ 不好的插件设计

class BadAgentPlugin(AgentPlugin):
    """
    问题：
    1. 职责不清：既做计划又做执行又做监控
    2. 工具泛滥：20+个工具让LLM选择困难
    3. 副作用隐蔽：工具调用会修改全局状态
    4. 错误处理缺失：异常直接抛出
    """

    async def get_tools(self) -> List[Dict]:
        return [
            # ❌ 工具定义模糊
            {"function": {"name": "do_something", "description": "处理各种任务"}},
            # ❌ 参数过多
            {"function": {"name": "complex_tool", "parameters": {"properties": {
                "param1": ..., "param2": ..., # ... 20个参数
            }}}},
            # ... 还有18个工具
        ]

    async def on_tool_call(self, tool_name: str, args: Dict) -> Optional[Dict]:
        # ❌ 无参数校验
        # ❌ 有副作用（修改全局状态）
        global_state.update(args)

        # ❌ 无错误处理
        result = risky_operation()  # 可能抛异常

        # ❌ 返回格式不一致
        return result  # 有时是Dict，有时是List
```

### 6.2 工具定义最佳实践

```python
# ✅ 好的工具定义

{
    "type": "function",
    "function": {
        # 1. 名称清晰：动词_名词
        "name": "assess_risk",

        # 2. 描述简洁：一句话说清功能与用途
        "description": "评估执行计划的风险等级，识别安防设备、异常时段、高风险操作",

        # 3. 参数精简：必需参数尽量少
        "parameters": {
            "type": "object",
            "properties": {
                # 必需参数
                "plan": {
                    "type": "object",
                    "description": "执行计划（含actions列表）"
                },
                # 可选参数
                "context": {
                    "type": "object",
                    "description": "上下文（当前时间、用户历史等）",
                    "default": {}
                }
            },
            "required": ["plan"]
        }
    }
}

# ❌ 不好的工具定义

{
    "type": "function",
    "function": {
        # ❌ 名称模糊
        "name": "process",

        # ❌ 描述冗长
        "description": "这个工具用于处理各种类型的请求，包括但不限于设备控制、数据分析、报告生成...",

        # ❌ 参数过多
        "parameters": {
            "type": "object",
            "properties": {
                "param1": {...},
                "param2": {...},
                # ... 15个参数
            },
            "required": ["param1", "param2", ..., "param10"]  # 太多必需参数
        }
    }
}
```

### 6.3 常见陷阱与避免方法

```python
# === 陷阱1：插件间循环依赖 ===

# ❌ 错误：PlannerAgent依赖RiskAgent，RiskAgent又依赖PlannerAgent
class PlannerAgentPlugin(AgentPlugin):
    def __init__(self, risk_agent: RiskAgentPlugin):  # ❌ 直接依赖
        self.risk_agent = risk_agent

class RiskAgentPlugin(AgentPlugin):
    def __init__(self, planner_agent: PlannerAgentPlugin):  # ❌ 循环依赖
        self.planner_agent = planner_agent

# ✅ 正确：通过ComposableAgent协调，插件间不直接依赖
class PlannerAgentPlugin(AgentPlugin):
    def __init__(self, memory_port: MemoryPort):  # ✅ 只依赖Port
        self.memory_port = memory_port

class RiskAgentPlugin(AgentPlugin):
    # ✅ 无外部依赖
    pass

# ComposableAgent负责协调
agent = ComposableAgent(
    plugins=[planner, risk],  # ✅ 扁平化组合
    ...
)


# === 陷阱2：工具调用无限循环 ===

# ❌ 错误：LLM可能陷入"生成计划→评估风险→重新生成计划"的死循环
# 原因：没有限制迭代次数

# ✅ 正确：在ComposableAgent中设置max_iterations
agent = ComposableAgent(
    plugins=[...],
    max_iterations=10  # ✅ 强制最大10轮迭代
)


# === 陷阱3：工具命名冲突 ===

# ❌ 错误：多个插件提供同名工具
class PlannerAgentPlugin(AgentPlugin):
    async def get_tools(self):
        return [{"function": {"name": "execute", ...}}]  # ❌ 通用名称

class DeviceAgentPlugin(AgentPlugin):
    async def get_tools(self):
        return [{"function": {"name": "execute", ...}}]  # ❌ 冲突！

# ✅ 正确：工具名加前缀
class PlannerAgentPlugin(AgentPlugin):
    async def get_tools(self):
        return [{"function": {"name": "planner_generate_plan", ...}}]  # ✅

class DeviceAgentPlugin(AgentPlugin):
    async def get_tools(self):
        return [{"function": {"name": "device_control", ...}}]  # ✅


# === 陷阱4：钩子函数修改共享状态 ===

# ❌ 错误：on_llm_request修改全局状态
class BadPlugin(AgentPlugin):
    async def on_llm_request(self, messages: List[Dict]) -> List[Dict]:
        global_cache.clear()  # ❌ 副作用！其他插件可能依赖这个缓存
        return messages

# ✅ 正确：钩子函数无副作用，只修改局部数据
class GoodPlugin(AgentPlugin):
    async def on_llm_request(self, messages: List[Dict]) -> List[Dict]:
        # ✅ 只修改messages的副本
        messages_copy = messages.copy()
        messages_copy.insert(0, {"role": "system", "content": "..."})
        return messages_copy
```

---

## 七、性能优化

### 7.1 并发执行优化

```python
# === 技巧1：工具调用自动并行 ===

# ComposableAgent已内置并发执行
# 当LLM返回多个tool_calls时，自动并行执行

# 示例：LLM同时调用3个工具
tool_calls = [
    {"function": {"name": "assess_risk", "arguments": {...}}},
    {"function": {"name": "search_user_preferences", "arguments": {...}}},
    {"function": {"name": "get_device_status", "arguments": {...}}}
]

# ComposableAgent._execute_tool_calls内部会自动：
tasks = [
    asyncio.create_task(self._execute_single_tool(call1)),
    asyncio.create_task(self._execute_single_tool(call2)),
    asyncio.create_task(self._execute_single_tool(call3))
]
results = await asyncio.gather(*tasks)  # ✅ 并行执行


# === 技巧2：插件初始化并行 ===

# ✅ 优化前：串行初始化（慢）
for plugin in self.plugins:
    await plugin.initialize()  # 每个等1秒 = 总共5秒

# ✅ 优化后：并行初始化（快）
await asyncio.gather(*[
    plugin.initialize()
    for plugin in self.plugins
])  # 并行执行 = 总共1秒
```

### 7.2 缓存策略

```python
# === 技巧1：工具列表缓存 ===

class ComposableAgent:
    def __init__(self, ...):
        self._tools_cache = None

    async def _get_all_tools(self) -> List[Dict]:
        # ✅ 缓存工具列表（避免每次请求都重新收集）
        if self._tools_cache is None:
            self._tools_cache = []
            for plugin in self.plugins:
                tools = await plugin.get_tools()
                self._tools_cache.extend(tools)

        return self._tools_cache


# === 技巧2：Memory检索结果缓存 ===

class MemoryAgentPlugin(AgentPlugin):
    def __init__(self, memory_port: MemoryPort):
        self.memory_port = memory_port
        self._pref_cache = {}  # {query_hash: result}
        self._cache_ttl = 300  # 5分钟TTL

    async def _search_preferences(self, query: str, topk: int):
        # 计算查询哈希
        cache_key = hashlib.md5(f"{query}-{topk}".encode()).hexdigest()

        # ✅ 检查缓存
        if cache_key in self._pref_cache:
            cached = self._pref_cache[cache_key]
            if time.time() - cached["timestamp"] < self._cache_ttl:
                logger.debug("memory_cache_hit", query=query)
                return cached["result"]

        # 缓存未命中，执行实际检索
        result = await self.memory_port.search(...)

        # ✅ 写入缓存
        self._pref_cache[cache_key] = {
            "result": result,
            "timestamp": time.time()
        }

        return result
```

### 7.3 性能监控

```python
# modules/control_agent/observability/multi_agent_metrics.py
from prometheus_client import Counter, Histogram, Gauge

# === Agent级别指标 ===

# 工具调用计数
tool_calls_total = Counter(
    'multi_agent_tool_calls_total',
    'Total tool calls',
    ['plugin', 'tool_name', 'status']
)

# 工具执行耗时
tool_execution_duration = Histogram(
    'multi_agent_tool_execution_duration_seconds',
    'Tool execution duration',
    ['plugin', 'tool_name'],
    buckets=[0.01, 0.05, 0.1, 0.5, 1.0, 5.0, 10.0]
)

# Agent迭代次数
agent_iterations = Histogram(
    'multi_agent_iterations',
    'Number of iterations per agent run',
    buckets=[1, 2, 3, 5, 10, 20]
)

# === 插件级别指标 ===

# 插件钩子调用计数
plugin_hook_calls_total = Counter(
    'multi_agent_plugin_hook_calls_total',
    'Total plugin hook calls',
    ['plugin', 'hook_name']
)

# 并发执行的工具数
concurrent_tools = Gauge(
    'multi_agent_concurrent_tools',
    'Number of tools executing concurrently'
)


# === 使用示例 ===

class ComposableAgent:
    async def _execute_single_tool(self, ...):
        start_time = time.time()

        try:
            result = await plugin.on_tool_call(tool_name, args)

            # ✅ 记录成功指标
            tool_calls_total.labels(
                plugin=plugin.name,
                tool_name=tool_name,
                status="success"
            ).inc()

            duration = time.time() - start_time
            tool_execution_duration.labels(
                plugin=plugin.name,
                tool_name=tool_name
            ).observe(duration)

            return result

        except Exception as e:
            # ✅ 记录失败指标
            tool_calls_total.labels(
                plugin=plugin.name,
                tool_name=tool_name,
                status="failed"
            ).inc()

            raise
```

---

## 八、总结

### 8.1 核心优势

1. **职责分离**：每个Agent只关注自己的领域（计划/风险/执行/记忆）
2. **并行执行**：多个工具调用自动并发，提升性能
3. **易于扩展**：增加新能力只需添加新插件，不影响现有逻辑
4. **可观测性强**：每个工具调用都可追踪、监控、调试
5. **错误恢复**：插件级别的错误处理与降级策略

### 8.2 关键设计原则

- ✅ **单一职责**：一个插件只做一类事情
- ✅ **最小依赖**：插件只依赖Port接口，不直接依赖其他插件
- ✅ **幂等性**：工具调用可重试，结果一致
- ✅ **标准化契约**：工具定义、响应格式统一
- ✅ **完善的钩子**：on_llm_request、on_llm_response、on_tool_call、on_error

### 8.3 WOW场景验证清单

- [ ] 支持复杂场景（4+个子任务）的自动分解
- [ ] 高风险操作自动识别并请求确认
- [ ] 用户偏好自动检索并应用到计划中
- [ ] 设备并行执行（Layer0、Layer1...）
- [ ] 执行结果自动记录到Memory
- [ ] 错误自动恢复（设备离线 → 替代设备）
- [ ] 完整的追踪链路（trace_id贯穿所有工具调用）

---

**参考文档**：
- [Control Agent 统一架构](./Control_Agent_Unified_Architecture.md)
- [上下文工程深度解析](./Context_Engineering_Deep_Dive.md)
- [沙箱安全指南](./Sandbox_Security_Guide.md)
