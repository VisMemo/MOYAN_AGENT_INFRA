# Event Bus Module

职责
- 在进程内提供极简的发布/订阅（publish/subscribe/clear）能力，用于编排层与服务层的事件解耦与测试桩。
- 该模块仅用于本仓库内的同步用例与单元测试，不承担跨进程/分布式消息职责。

公共 API（自 `modules.event_bus` 入口显式导出）
- `bus.subscribe(event: str, handler: Callable[[dict], None]) -> None`
- `bus.publish(event: str, payload: dict) -> None`
- `bus.clear(event: str | None = None) -> None`

输入/输出契约
- `event`: 点分命名空间，推荐 `<module>.<entity>.<verb>`（例如 `memory.ready`）。
- `payload`: 结构化字典，禁止携带不可序列化对象；由发布方与订阅方在各自模块 README 中约定最小字段集合。

数据流与边界
- 该模块为共享基础设施（infra）；不包含业务逻辑；不得反向依赖任一 feature 模块。
- 调用方通过依赖注入将 `publish` 传递至服务层，避免在领域层出现副作用。

可靠性与约束
- 发布行为为同步、非阻塞队列：处理器异常被吞掉以保证调用方不受干扰（见单测）。
- 对于生产级别的异步、重试、背压、死信等策略，请接入外部 MQ（Kafka/RabbitMQ）或独立进程总线；本模块不提供。

示例
```python
from modules.event_bus import bus as event_bus

captured: list[dict] = []
event_bus.clear("memory_ready")
event_bus.subscribe("memory_ready", lambda p: captured.append(p))
event_bus.publish("memory_ready", {"clip_id": "abc"})
assert captured[0]["clip_id"] == "abc"
```

测试
- 见 `modules/event_bus/tests/test_bus.py`，覆盖订阅/发布/清理与异常吞吐行为。

