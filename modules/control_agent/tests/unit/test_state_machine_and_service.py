from __future__ import annotations

from typing import Optional


def test_control_service_happy_path_light_on() -> None:
    from control_agent.application.control_service import ControlService
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    from control_agent.ports.device_port import DevicePort, DeviceResult

    class FakeMemory(MemoryPort):  # type: ignore[misc]
        async def search(self, query, *, topk=10, filters: Optional[SearchFilters] = None, expand_graph=True, threshold=None):  # noqa: ANN001,E501
            return SearchResult(hits=[], neighbors={}, hints="偏好：客厅灯光偏亮", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True):  # pragma: no cover - not used
            return "v1"

        async def update(self, entries):  # pragma: no cover - not used
            return "v1"

        async def delete(self, entry_ids):  # pragma: no cover - not used
            return "v1"

        async def link(self, edges):  # pragma: no cover - not used
            return "v1"

    class FakeDevice(DevicePort):  # type: ignore[misc]
        async def execute(self, action):  # noqa: ANN001
            return DeviceResult(action_id=action.action_id, status="success", execution_time_ms=5)

        async def get_status(self, target):  # noqa: ANN001
            return {"status": "ok"}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    service = ControlService(memory=FakeMemory(), device=FakeDevice())

    import asyncio
    result = asyncio.get_event_loop().run_until_complete(
        service.handle(intent_text="把客厅灯打开", user_id=["u1"], memory_domain="home", run_id="r1")
    )
    assert result.status == "success"
    assert result.plan is not None
    assert any(a.name == "turn_on" for a in result.plan.actions)


def test_control_service_requires_confirmation_lock_door() -> None:
    from control_agent.application.control_service import ControlService
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    from control_agent.ports.device_port import DevicePort, DeviceResult

    class FakeMemory(MemoryPort):  # type: ignore[misc]
        async def search(self, query, *, topk=10, filters: Optional[SearchFilters] = None, expand_graph=True, threshold=None):  # noqa: ANN001,E501
            return SearchResult(hits=[], neighbors={}, hints="安防策略：夜间锁门", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True):  # pragma: no cover - not used
            return "v1"

        async def update(self, entries):  # pragma: no cover - not used
            return "v1"

        async def delete(self, entry_ids):  # pragma: no cover - not used
            return "v1"

        async def link(self, edges):  # pragma: no cover - not used
            return "v1"

    class FakeDevice(DevicePort):  # type: ignore[misc]
        async def execute(self, action):  # noqa: ANN001
            return DeviceResult(action_id=action.action_id, status="success", execution_time_ms=5)

        async def get_status(self, target):  # noqa: ANN001
            return {"status": "ok"}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    service = ControlService(memory=FakeMemory(), device=FakeDevice())

    import asyncio
    result = asyncio.get_event_loop().run_until_complete(
        service.handle(intent_text="请帮我锁门", user_id=["u1"], memory_domain="home", run_id="r1")
    )
    assert result.status == "awaiting_confirmation"
    assert result.confirmation_request is not None
