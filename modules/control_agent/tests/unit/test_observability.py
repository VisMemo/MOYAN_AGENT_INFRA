from __future__ import annotations


def test_metrics_and_logs_happy_path() -> None:
    from control_agent.application.control_service import ControlService
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    from control_agent.ports.device_port import DevicePort, DeviceResult
    from control_agent.observability.metrics import get_metrics
    from control_agent.observability.logging import get_log_buffer

    class FakeMemory(MemoryPort):  # type: ignore[misc]
        async def search(self, query, *, topk=10, filters: SearchFilters | None = None, expand_graph=True, threshold=None):  # noqa: ANN001,E501
            return SearchResult(hits=[], neighbors={}, hints="", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True):  # pragma: no cover
            return "v1"

        async def update(self, entries):  # pragma: no cover
            return "v1"

        async def delete(self, entry_ids):  # pragma: no cover
            return "v1"

        async def link(self, edges):  # pragma: no cover
            return "v1"

    class FakeDevice(DevicePort):  # type: ignore[misc]
        async def execute(self, action):  # noqa: ANN001
            return DeviceResult(action_id=action.action_id, status="success")

        async def get_status(self, target):  # noqa: ANN001
            return {"status": "ok"}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    # reset buffers
    get_metrics().reset()
    get_log_buffer().reset()

    svc = ControlService(memory=FakeMemory(), device=FakeDevice())
    import asyncio
    res = asyncio.get_event_loop().run_until_complete(
        svc.handle(intent_text="把客厅灯打开", user_id=["u1"], memory_domain="home", run_id="r1")
    )
    assert res.status in {"success", "awaiting_confirmation"}

    # metrics recorded
    m = get_metrics()
    assert any(v > 0 for v in m.requests.values())
    assert any(len(v) > 0 for v in m.latency_sec.values())

    # logs include retrieve/finish at least
    logs = get_log_buffer().entries
    events = [e.get("event") for e in logs]
    assert "control.retrieve" in events
    assert "control.finish" in events

