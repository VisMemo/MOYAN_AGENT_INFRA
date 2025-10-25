# Control Agent：模块集成指南（与统一架构对齐）
> Archived (moved from docs/ on 2025-10-03)

> 提示：本指南专注端口与对接示例。总体架构、数据流与状态机请参阅《1-Unified_Architecture.md》。
> SSE 事件与 Tool JSON Schema 的权威定义见《appendix-01-Contracts_SSE_and_Tool_Schema.md》。

## 一、集成概览

Control Agent 依赖三个核心外部模块：

```mermaid
graph LR
    subgraph "Control Agent"
        CA[ControlService]
    end

    subgraph "Memory Module"
        direction TB
        MS[MemoryService]
        Q[(Qdrant)]
        N[(Neo4j)]
        MS --> Q
        MS --> N
    end

    subgraph "CAL Gateway"
        direction TB
        CAL[CAL Gateway]
        HA[Home Assistant]
        MAT[Matter]
        CAL --> HA
        CAL --> MAT
    end

    subgraph "Event Bus"
        EB[EventBus<br/>NATS/Redis]
    end

    CA -->|search/write/update/delete/link| MS
    CA -->|execute/get_status| CAL
    CA <-->|publish/subscribe| EB

    style CA fill:#4CAF50
    style MS fill:#2196F3
    style CAL fill:#FF9800
    style EB fill:#9C27B0
```

## 二、Memory Module 集成

### 1. 依赖接口

Control Agent 通过 `MemoryPort` 与 Memory Module 交互：

```python
# modules/control_agent/ports/memory_port.py
from typing import Protocol, List, Optional, Dict, Any
from modules.memory.contracts.memory_models import MemoryEntry, Edge, SearchFilters, SearchResult

class MemoryPort(Protocol):
    """记忆服务端口 - Control Agent 的记忆依赖抽象"""

    async def search(
        self,
        query: str,
        *,
        topk: int = 10,
        filters: Optional[SearchFilters] = None,
        expand_graph: bool = True,
        threshold: Optional[float] = None,
    ) -> SearchResult:
        """
        检索相关记忆

        Args:
            query: 查询文本（用户意图）
            topk: 返回Top K结果
            filters: 过滤条件（user_id, memory_domain, modality等）
            expand_graph: 是否扩展图邻域
            threshold: 相似度阈值

        Returns:
            SearchResult: 包含 hits, neighbors, hints, trace
        """
        ...

    async def write(
        self,
        entries: List[MemoryEntry],
        links: Optional[List[Edge]] = None,
        *,
        upsert: bool = True
    ) -> str:
        """
        批量写入记忆

        Args:
            entries: 记忆条目列表
            links: 关系边列表
            upsert: 是否更新已存在的条目

        Returns:
            version: 写入的版本号
        """
        ...

    async def update(
        self,
        memory_id: str,
        patch: Dict[str, Any],
        *,
        reason: Optional[str] = None,
        confirm: Optional[bool] = None
    ) -> str:
        """
        更新单条记忆

        Args:
            memory_id: 记忆ID
            patch: 更新的字段（支持metadata/importance/ttl等）
            reason: 更新原因（审计用）
            confirm: 敏感操作的确认标志

        Returns:
            version: 新版本号
        """
        ...

    async def delete(
        self,
        memory_id: str,
        *,
        soft: bool = True,
        reason: Optional[str] = None,
        confirm: Optional[bool] = None
    ) -> str:
        """
        删除记忆

        Args:
            memory_id: 记忆ID
            soft: 软删除（保留审计记录）
            reason: 删除原因
            confirm: 确认标志

        Returns:
            version: 删除版本号
        """
        ...

    async def link(
        self,
        src_id: str,
        dst_id: str,
        rel_type: str,
        *,
        weight: Optional[float] = None,
        confirm: Optional[bool] = None
    ) -> bool:
        """
        建立记忆关系

        Args:
            src_id: 源记忆ID
            dst_id: 目标记忆ID
            rel_type: 关系类型（prefer/executed/triggered_by等）
            weight: 关系权重
            confirm: 敏感关系的确认标志

        Returns:
            success: 是否成功
        """
        ...

    async def health(self) -> Dict[str, Any]:
        """健康检查"""
        ...
```

### 2. 使用场景

#### 场景 1：检索历史相似请求

```python
async def _retrieve_similar_requests(
    self,
    intent: str,
    user_id: List[str],
    memory_domain: str
) -> List[MemoryEntry]:
    """检索历史中的相似请求"""

    # 构建过滤条件
    filters = SearchFilters(
        user_id=user_id,
        memory_domain=memory_domain,
        memory_type=["episodic"],  # 情节记忆
        source=["ctrl"],  # 来自 control agent
        modality=["structured"],  # 结构化数据
    )

    # 检索
    result = await self.memory_port.search(
        query=intent,
        topk=10,
        filters=filters,
        expand_graph=True,  # 扩展相关记忆
        threshold=0.7,  # 相似度阈值
    )

    return result.hits
```

#### 场景 2：写入执行记录

```python
async def _record_execution(
    self,
    request: ControlRequest,
    plan: ExecutionPlan,
    results: List[ActionResult],
    duration_ms: int
) -> str:
    """记录执行历史"""

    # 1. 创建情节记忆（episodic）
    episodic_entry = MemoryEntry(
        kind="episodic",
        modality="structured",
        contents=[f"Executed: {request.intent}"],
        metadata={
            "request_id": request.request_id,
            "trace_id": request.trace_id,
            "user_id": request.user_id,
            "memory_domain": request.memory_domain,
            "run_id": request.run_id,
            "source": "ctrl",
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "intent": request.intent,
            "plan_id": plan.plan_id,
            "actions_count": len(results),
            "duration_ms": duration_ms,
            "status": "success" if all(r.status == "success" for r in results) else "partial",
        }
    )

    # 2. 创建语义记忆（semantic，提取偏好）
    semantic_entries = []
    if self._should_extract_preference(request, results):
        preference = self._extract_preference(request, results)
        semantic_entries.append(MemoryEntry(
            kind="semantic",
            modality="text",
            contents=[preference],
            metadata={
                "user_id": request.user_id,
                "memory_domain": request.memory_domain,
                "source": "ctrl",
                "preference_type": "device_control",
            }
        ))

    # 3. 创建关系边
    links = []
    for result in results:
        # 将执行的动作关联到情节记忆
        links.append(Edge(
            src_id=result.action.action_id,
            dst_id=episodic_entry.id,
            rel_type="executed",
            weight=1.0 if result.status == "success" else 0.5
        ))

    # 4. 批量写入
    version = await self.memory_port.write(
        entries=[episodic_entry] + semantic_entries,
        links=links,
        upsert=True
    )

    return version
```

#### 场景 3：更新记忆重要性

```python
async def _boost_memory_importance(
    self,
    memory_id: str,
    boost_factor: float = 0.2
):
    """提升记忆重要性（用户重复访问）"""

    await self.memory_port.update(
        memory_id=memory_id,
        patch={
            "metadata.importance": f"$increment:{boost_factor}",  # 增量更新
            "metadata.last_accessed": datetime.now(timezone.utc).isoformat(),
        },
        reason="User repeated similar request",
    )
```

### 3. 三键（user_id / memory_domain / run_id）使用规范

```python
class MemoryKeyStrategy:
    """记忆三键策略"""

    @staticmethod
    def from_request(request: ControlRequest) -> Dict[str, Any]:
        """从请求中提取三键"""
        return {
            # user_id: 用户标识列表（支持多值，如家庭成员）
            "user_id": request.user_id,

            # memory_domain: 记忆域（隔离不同场景的记忆）
            "memory_domain": request.memory_domain or "general",

            # run_id: 会话ID（用于多轮对话上下文）
            "run_id": request.run_id or f"session_{request.request_id}",
        }

    @staticmethod
    def build_filters(keys: Dict[str, Any], **kwargs) -> SearchFilters:
        """构建检索过滤器"""
        return SearchFilters(
            user_id=keys["user_id"],
            memory_domain=keys["memory_domain"],
            run_id=keys.get("run_id"),
            **kwargs
        )
```

### 4. 性能优化建议

```python
class MemoryOptimizer:
    """Memory 调用优化"""

    def __init__(self, memory_port: MemoryPort):
        self.memory_port = memory_port
        self.cache = TTLCache(maxsize=100, ttl=300)  # 5分钟缓存

    async def search_with_cache(
        self,
        query: str,
        filters: SearchFilters
    ) -> SearchResult:
        """带缓存的检索"""
        cache_key = self._build_cache_key(query, filters)

        # 检查缓存
        if cache_key in self.cache:
            return self.cache[cache_key]

        # 调用 Memory
        result = await self.memory_port.search(query=query, filters=filters)

        # 写入缓存
        self.cache[cache_key] = result
        return result

    async def batch_write(
        self,
        entries_buffer: List[MemoryEntry],
        flush_threshold: int = 10
    ):
        """批量写入（降低 QPS）"""
        if len(entries_buffer) >= flush_threshold:
            await self.memory_port.write(entries_buffer)
            entries_buffer.clear()
```

## 三、CAL Gateway 集成

### 1. 依赖接口

```python
# modules/control_agent/ports/device_port.py
from typing import Protocol, Dict, Any
from shared.types.devices import Action, DeviceResult

class DevicePort(Protocol):
    """设备控制端口 - Control Agent 的设备依赖抽象"""

    async def execute(self, action: Action) -> DeviceResult:
        """
        执行设备动作

        Args:
            action: 标准化的设备动作

        Returns:
            DeviceResult: 执行结果（status/data/error/duration）
        """
        ...

    async def get_status(self, target: str) -> Dict[str, Any]:
        """
        获取设备状态

        Args:
            target: 设备标识（如 "light.living_room"）

        Returns:
            设备状态字典
        """
        ...

    async def list_devices(
        self,
        device_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        """
        列出可用设备

        Args:
            device_type: 设备类型过滤（light/climate/lock等）

        Returns:
            设备列表
        """
        ...

    async def health(self) -> Dict[str, Any]:
        """健康检查"""
        ...
```

### 2. 使用场景

#### 场景 1：执行单个动作

```python
async def _execute_action(
    self,
    action: Action
) -> ActionResult:
    """执行单个动作并处理重试"""

    start_time = datetime.now(timezone.utc)
    attempts = 0
    max_attempts = action.retry_policy.max_attempts if action.retry_policy else 3

    while attempts < max_attempts:
        attempts += 1

        try:
            # 调用 CAL Gateway
            device_result = await self.device_port.execute(action)

            # 成功
            if device_result.status == "success":
                return ActionResult(
                    action_id=action.action_id,
                    action=action,
                    status="success",
                    attempts=attempts,
                    device_result=device_result,
                    started_at=start_time,
                    completed_at=datetime.now(timezone.utc),
                    duration_ms=(datetime.now(timezone.utc) - start_time).total_seconds() * 1000,
                )

            # 失败但不重试
            if device_result.status not in ["timeout", "unavailable"]:
                return ActionResult(
                    action_id=action.action_id,
                    action=action,
                    status="failed",
                    attempts=attempts,
                    device_result=device_result,
                    started_at=start_time,
                    completed_at=datetime.now(timezone.utc),
                    duration_ms=(datetime.now(timezone.utc) - start_time).total_seconds() * 1000,
                    error=ErrorInfo(
                        code="device_execution_failed",
                        message=device_result.error_message,
                    )
                )

            # 需要重试
            if attempts < max_attempts:
                backoff = 2 ** (attempts - 1)  # 指数退避
                await asyncio.sleep(backoff)

        except asyncio.TimeoutError:
            if attempts < max_attempts:
                await asyncio.sleep(2 ** (attempts - 1))
            else:
                return ActionResult(
                    action_id=action.action_id,
                    action=action,
                    status="timeout",
                    attempts=attempts,
                    started_at=start_time,
                    completed_at=datetime.now(timezone.utc),
                    duration_ms=action.timeout_seconds * 1000,
                    error=ErrorInfo(code="timeout", message="Action timeout"),
                )

    # 所有重试失败
    return ActionResult(
        action_id=action.action_id,
        action=action,
        status="failed",
        attempts=attempts,
        started_at=start_time,
        completed_at=datetime.now(timezone.utc),
        duration_ms=(datetime.now(timezone.utc) - start_time).total_seconds() * 1000,
        error=ErrorInfo(code="max_retries_exceeded", message="All retries failed"),
    )
```

#### 场景 2：并行执行多个动作

```python
async def _execute_parallel_actions(
    self,
    actions: List[Action]
) -> List[ActionResult]:
    """并行执行多个动作"""

    # 使用 asyncio.gather 并发执行
    results = await asyncio.gather(*[
        self._execute_action(action)
        for action in actions
    ], return_exceptions=True)

    # 处理异常
    processed_results = []
    for i, result in enumerate(results):
        if isinstance(result, Exception):
            processed_results.append(ActionResult(
                action_id=actions[i].action_id,
                action=actions[i],
                status="failed",
                attempts=1,
                started_at=datetime.now(timezone.utc),
                completed_at=datetime.now(timezone.utc),
                duration_ms=0,
                error=ErrorInfo.from_exception(result),
            ))
        else:
            processed_results.append(result)

    return processed_results
```

#### 场景 3：获取设备状态（用于计划生成）

```python
async def _get_device_states(
    self,
    device_targets: List[str]
) -> Dict[str, Dict[str, Any]]:
    """批量获取设备状态"""

    # 并行获取
    states = await asyncio.gather(*[
        self.device_port.get_status(target)
        for target in device_targets
    ], return_exceptions=True)

    # 构建状态字典
    device_states = {}
    for target, state in zip(device_targets, states):
        if isinstance(state, Exception):
            device_states[target] = {"state": "unknown", "error": str(state)}
        else:
            device_states[target] = state

    return device_states
```

### 3. 动作构造辅助

```python
class ActionBuilder:
    """动作构造器"""

    @staticmethod
    def turn_on_light(
        target: str,
        brightness: Optional[int] = None,
        color: Optional[str] = None
    ) -> Action:
        """开灯动作"""
        parameters = {}
        if brightness is not None:
            parameters["brightness"] = brightness
        if color is not None:
            parameters["color"] = color

        return Action(
            target=target,
            target_type="light",
            operation="turn_on",
            parameters=parameters,
            risk_level="low",
            reversible=True,
            timeout_seconds=15,
        )

    @staticmethod
    def lock_door(target: str) -> Action:
        """锁门动作（高风险）"""
        return Action(
            target=target,
            target_type="lock",
            operation="lock",
            parameters={},
            risk_level="high",  # 安防设备
            critical=True,  # 关键动作
            reversible=True,
            timeout_seconds=30,
        )

    @staticmethod
    def set_climate(
        target: str,
        temperature: float,
        mode: str = "auto"
    ) -> Action:
        """设置空调"""
        return Action(
            target=target,
            target_type="climate",
            operation="set_temperature",
            parameters={
                "temperature": temperature,
                "mode": mode,
            },
            risk_level="low",
            reversible=True,
            timeout_seconds=20,
        )
```

## 四、Event Bus 集成

### 1. 依赖接口

```python
# modules/control_agent/ports/event_bus_port.py
from typing import Protocol, Callable, Awaitable
from shared.types.events import Event

class EventBusPort(Protocol):
    """事件总线端口"""

    async def publish(
        self,
        topic: str,
        event: Event
    ) -> None:
        """
        发布事件

        Args:
            topic: 主题名称（如 "control.completed"）
            event: 事件对象
        """
        ...

    async def subscribe(
        self,
        topic: str,
        handler: Callable[[Event], Awaitable[None]]
    ) -> str:
        """
        订阅事件

        Args:
            topic: 主题名称（支持通配符，如 "observer.*"）
            handler: 事件处理函数

        Returns:
            subscription_id: 订阅ID
        """
        ...

    async def unsubscribe(self, subscription_id: str) -> None:
        """取消订阅"""
        ...
```

### 2. 发布事件

#### 发布执行完成事件

```python
async def _publish_completion_event(
    self,
    request: ControlRequest,
    result: ControlResult
):
    """发布执行完成事件"""

    event = Event(
        type="system_alert",
        source="control_agent",
        payload={
            "event_type": "control_completed",
            "request_id": request.request_id,
            "trace_id": request.trace_id,
            "user_id": request.user_id,
            "intent": request.intent,
            "status": result.status,
            "actions_count": len(result.actions_executed),
            "duration_ms": result.execution_time_ms,
        },
        priority=3 if result.status == "success" else 1,
    )

    await self.event_bus.publish("control.completed", event)
```

#### 发布确认请求事件

```python
async def _publish_confirmation_request(
    self,
    confirmation: ConfirmationRequest
):
    """发布确认请求事件（通知UI）"""

    event = Event(
        type="user_request",
        source="control_agent",
        payload={
            "event_type": "confirmation_required",
            "confirmation_id": confirmation.confirmation_id,
            "title": confirmation.title,
            "description": confirmation.description,
            "risk_factors": [f.dict() for f in confirmation.risk_factors],
            "expires_at": confirmation.expires_at.isoformat() if confirmation.expires_at else None,
        },
        priority=2,  # 高优先级
    )

    await self.event_bus.publish("control.confirmation_request", event)
```

### 3. 订阅事件

#### 订阅 Observer 提案

```python
class ControlService:
    """Control Service"""

    async def start(self):
        """启动服务并订阅事件"""

        # 订阅 Observer 提案
        await self.event_bus.subscribe(
            "observer.proposal",
            self._handle_observer_proposal
        )

        # 订阅确认响应
        await self.event_bus.subscribe(
            "control.confirmation_response",
            self._handle_confirmation_response
        )

    async def _handle_observer_proposal(self, event: Event):
        """处理 Observer 提案"""
        proposal_data = event.payload

        # 转换为 ObserverProposal
        proposal = ObserverProposal(**proposal_data)

        # 转换为 ControlRequest
        request = proposal.to_control_request()

        # 处理请求
        result = await self.handle_request(request)

        # 如果需要确认，发布确认请求
        if result.status == "pending_confirmation":
            await self._publish_confirmation_request(result.confirmation_request)

    async def _handle_confirmation_response(self, event: Event):
        """处理确认响应"""
        response_data = event.payload

        # 恢复会话并继续执行
        confirmation_id = response_data["confirmation_id"]
        approved = response_data["approved"]

        await self._resume_session(confirmation_id, approved)
```

## 五、依赖注入与配置

### 1. 依赖注入容器

```python
# modules/control_agent/application/container.py
from dataclasses import dataclass

@dataclass
class ControlAgentContainer:
    """Control Agent 依赖容器"""

    # 端口实现
    memory_port: MemoryPort
    device_port: DevicePort
    event_bus: EventBusPort

    # 领域服务
    planner: Planner
    risk_assessor: RiskAssessor

    # 应用服务
    control_service: ControlService
    state_machine: StateMachine

    @classmethod
    def create(cls, config: Dict[str, Any]):
        """创建容器"""

        # 创建端口实现
        memory_port = MemoryServiceClient(config["memory"])
        device_port = CALGatewayClient(config["cal_gateway"])
        event_bus = EventBusClient(config["event_bus"])

        # 创建领域服务
        planner = Planner(config["planner"])
        risk_assessor = RiskAssessor(config["risk_policy"])

        # 创建应用服务
        state_machine = StateMachine(
            memory_port=memory_port,
            device_port=device_port,
            event_bus=event_bus,
            planner=planner,
            risk_assessor=risk_assessor,
        )

        control_service = ControlService(
            memory_port=memory_port,
            device_port=device_port,
            event_bus=event_bus,
            state_machine=state_machine,
        )

        return cls(
            memory_port=memory_port,
            device_port=device_port,
            event_bus=event_bus,
            planner=planner,
            risk_assessor=risk_assessor,
            control_service=control_service,
            state_machine=state_machine,
        )
```

### 2. 配置文件

```yaml
# config/control_agent.yaml
control_agent:
  # Memory 配置
  memory:
    service_url: "http://localhost:8001"
    api_token: "${MEMORY_API_TOKEN}"
    timeout_seconds: 5
    default_topk: 20
    cache_enabled: true
    cache_ttl: 300

  # CAL Gateway 配置
  cal_gateway:
    service_url: "http://localhost:8002"
    api_token: "${CAL_API_TOKEN}"
    timeout_seconds: 15
    retry_max_attempts: 3
    retry_backoff_base: 2

  # Event Bus 配置
  event_bus:
    type: "nats"  # nats/redis/inmem
    url: "nats://localhost:4222"
    max_reconnect: 10

  # Planner 配置
  planner:
    llm_provider: "openai"
    llm_model: "gpt-4"
    llm_api_key: "${OPENAI_API_KEY}"
    fallback_to_rules: true
    use_memory_for_planning: true

  # 风险策略
  risk_policy:
    security_devices_pattern: "^(lock|alarm|door|camera)\\."
    unusual_time_start: 23
    unusual_time_end: 6
    default_requires_confirmation: false
    critical_always_confirm: true
```

## 六、集成测试

### 1. Memory 集成测试

```python
@pytest.mark.integration
async def test_memory_integration():
    """测试 Memory 集成"""

    # 准备
    memory_port = MemoryServiceClient({
        "service_url": "http://localhost:8001"
    })

    # 写入测试数据
    entry = MemoryEntry(
        kind="episodic",
        modality="structured",
        contents=["Test control execution"],
        metadata={
            "user_id": ["test_user"],
            "memory_domain": "test",
            "source": "ctrl",
        }
    )

    version = await memory_port.write([entry])
    assert version is not None

    # 检索测试
    result = await memory_port.search(
        query="Test control",
        filters=SearchFilters(
            user_id=["test_user"],
            memory_domain="test",
        )
    )

    assert len(result.hits) > 0
    assert result.hits[0].entry.contents[0] == "Test control execution"
```

### 2. CAL Gateway 集成测试

```python
@pytest.mark.integration
async def test_cal_gateway_integration():
    """测试 CAL Gateway 集成"""

    # 准备
    device_port = CALGatewayClient({
        "service_url": "http://localhost:8002"
    })

    # 获取设备列表
    devices = await device_port.list_devices(device_type="light")
    assert len(devices) > 0

    # 执行动作
    action = Action(
        target="light.test",
        target_type="light",
        operation="turn_on",
        parameters={"brightness": 50},
        risk_level="low",
    )

    result = await device_port.execute(action)
    assert result.status in ["success", "unavailable"]  # 设备可能不在线
```

### 3. 端到端集成测试

```python
@pytest.mark.integration
async def test_end_to_end_control_flow():
    """测试端到端控制流程"""

    # 创建容器
    container = ControlAgentContainer.create(load_test_config())

    # 发起请求
    request = ControlRequest(
        type="user_direct",
        intent="Turn on the living room lights",
        user_id=["test_user"],
        memory_domain="test",
    )

    # 执行
    result = await container.control_service.handle_request(request)

    # 验证
    assert result.status in ["success", "pending_confirmation"]
    assert result.plan is not None
    assert len(result.actions_executed) > 0

    # 验证记忆已写入
    memory_result = await container.memory_port.search(
        query="Turn on the living room lights",
        filters=SearchFilters(user_id=["test_user"], memory_domain="test")
    )
    assert len(memory_result.hits) > 0
```

## 七、故障处理

### 1. Memory Service 不可用

```python
class MemoryPortWithFallback:
    """带降级的 Memory Port"""

    def __init__(self, memory_port: MemoryPort, cache: Cache):
        self.memory_port = memory_port
        self.cache = cache

    async def search(self, query: str, **kwargs) -> SearchResult:
        try:
            result = await self.memory_port.search(query, **kwargs)
            # 更新缓存
            self.cache.set(self._cache_key(query, kwargs), result)
            return result
        except MemoryServiceUnavailable:
            # 使用缓存
            cached = self.cache.get(self._cache_key(query, kwargs))
            if cached:
                logger.warning("Memory service unavailable, using cache")
                return cached
            # 返回空结果
            logger.warning("Memory service unavailable, no cache, using empty result")
            return SearchResult(hits=[], neighbors={}, hints="", trace={})
```

### 2. CAL Gateway 不可用

```python
class DevicePortWithCircuitBreaker:
    """带熔断的 Device Port"""

    def __init__(self, device_port: DevicePort):
        self.device_port = device_port
        self.failures = 0
        self.circuit_open = False
        self.last_failure_time = None

    async def execute(self, action: Action) -> DeviceResult:
        # 检查熔断状态
        if self.circuit_open:
            if (datetime.now(timezone.utc) - self.last_failure_time).seconds > 60:
                self.circuit_open = False  # 尝试恢复
                self.failures = 0
            else:
                return DeviceResult(
                    action_id=action.action_id,
                    status="failed",
                    error_message="Circuit breaker open",
                    execution_time_ms=0,
                )

        try:
            result = await self.device_port.execute(action)

            # 成功，重置失败计数
            self.failures = 0
            return result

        except Exception as e:
            self.failures += 1
            self.last_failure_time = datetime.now(timezone.utc)

            # 触发熔断
            if self.failures >= 5:
                self.circuit_open = True
                logger.error("Circuit breaker opened after 5 failures")

            raise
```

---

## 八、最佳实践

### 1. Memory 调用

- ✅ **使用三键过滤**：始终传递 user_id/memory_domain/run_id
- ✅ **设置合理的 topk**：避免检索过多无用记忆
- ✅ **启用图扩展**：expand_graph=True 获取关联记忆
- ✅ **使用缓存**：高频查询使用缓存减少延迟
- ✅ **批量写入**：积攒到一定数量再写入，降低 QPS

### 2. CAL Gateway 调用

- ✅ **设置超时**：每个动作设置合理的超时时间
- ✅ **实现重试**：网络故障时自动重试（指数退避）
- ✅ **幂等保证**：使用 action_id 防止重复执行
- ✅ **并行执行**：独立动作使用 asyncio.gather 并发执行
- ✅ **优雅降级**：设备不可用时返回明确错误，不阻塞流程

### 3. Event Bus 使用

- ✅ **明确主题命名**：使用 `module.event_type` 格式
- ✅ **设置优先级**：紧急事件使用高优先级
- ✅ **异常处理**：事件处理失败不影响其他订阅者
- ✅ **解耦发布**：发布事件后立即返回，不等待响应
- ✅ **结构化 payload**：使用明确的 JSON schema

---

## 下一步阅读

- [04-LLM_Integration.md](./04-LLM_Integration.md) - LLM 驱动的意图理解与计划生成
- [05-Deployment.md](./05-Deployment.md) - 部署与运维指南
