from __future__ import annotations


def test_render_prometheus_has_core_metrics() -> None:
    from control_agent.observability.metrics import get_metrics
    from control_agent.observability.metrics_exporter import render_prometheus

    m = get_metrics()
    m.reset()
    m.inc_request("short", "tool", "success")
    m.observe_latency("short", "success", 0.123)

    text = render_prometheus()
    assert "control_agent_requests_total" in text
    assert "control_agent_latency_seconds_sum" in text


def test_trace_id_propagated_to_result_and_logs() -> None:
    from control_agent.application.control_service import ControlService
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    from control_agent.ports.device_port import DevicePort, DeviceResult
    from control_agent.observability.logging import get_log_buffer

    class DummyMem(MemoryPort):  # type: ignore[misc]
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

    class DummyDev(DevicePort):  # type: ignore[misc]
        async def execute(self, action):  # noqa: ANN001
            return DeviceResult(action_id=action.action_id, status="success")

        async def get_status(self, target):  # noqa: ANN001
            return {}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    get_log_buffer().reset()

    svc = ControlService(memory=DummyMem(), device=DummyDev())
    import asyncio
    res = asyncio.get_event_loop().run_until_complete(
        svc.handle(intent_text="把客厅灯打开", user_id=["u1"], memory_domain="home", run_id="r1")
    )
    assert res.trace_id is not None and isinstance(res.trace_id, str) and len(res.trace_id) >= 16
    # logs include the trace_id
    events = [e for e in get_log_buffer().entries if e.get("event") == "control.finish"]
    assert any(e.get("trace_id") == res.trace_id for e in events)

