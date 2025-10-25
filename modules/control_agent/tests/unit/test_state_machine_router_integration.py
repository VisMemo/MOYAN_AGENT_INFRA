from __future__ import annotations

from typing import Any, Dict, List, Optional


def test_state_machine_sets_route_and_mode_hint() -> None:
    from control_agent.application import state_machine
    from control_agent.application.router import Router
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    from control_agent.ports.device_port import DevicePort, DeviceResult

    class FakeMemory(MemoryPort):  # type: ignore[misc]
        async def search(self, query: str, *, topk: int = 10, filters: Optional[SearchFilters] = None, expand_graph: bool = True, threshold: Optional[float] = None) -> SearchResult:  # noqa: E501
            return SearchResult(hits=[], neighbors={}, hints="", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True) -> str:  # pragma: no cover - not used
            return "v1"

        async def update(self, entries) -> str:  # pragma: no cover - not used
            return "v1"

        async def delete(self, entry_ids) -> str:  # pragma: no cover - not used
            return "v1"

        async def link(self, edges) -> str:  # pragma: no cover - not used
            return "v1"

    class FakeDevice(DevicePort):  # type: ignore[misc]
        async def execute(self, action):  # noqa: ANN001
            return DeviceResult(action_id=action.action_id, status="success", execution_time_ms=1)

        async def get_status(self, target):  # noqa: ANN001
            return {"status": "ok"}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    session: Dict[str, Any] = {
        "user_id": ["u1"],
        "memory_domain": "home",
        "run_id": "r1",
        "intent_text": "把客厅灯打开",
    }
    ctx: Dict[str, Any] = {
        "memory_port": FakeMemory(),
        "device_port": FakeDevice(),
        "router": Router(llm=None),  # heuristic
        "context_builder": None,
        "risk_policy": {"security_devices_pattern": "lock|door|alarm"},
    }

    import asyncio
    result = asyncio.get_event_loop().run_until_complete(state_machine.run(session, ctx))

    assert session.get("route") == "tool"
    assert session.get("mode_hint") == "short"
    assert result.status in {"success", "awaiting_confirmation"}

