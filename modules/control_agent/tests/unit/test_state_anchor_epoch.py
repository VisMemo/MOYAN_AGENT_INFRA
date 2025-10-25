from __future__ import annotations


def test_state_anchor_epoch_update_on_confirmation() -> None:
    from control_agent.application.control_service import ControlService
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    from control_agent.ports.device_port import DevicePort, DeviceResult
    from control_agent.application.context.builder import ContextBuilder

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
            # Execution will not be reached when confirmation is required
            return DeviceResult(action_id=action.action_id, status="success")

        async def get_status(self, target):  # noqa: ANN001
            return {"status": "ok"}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    builder = ContextBuilder()
    svc = ControlService(memory=FakeMemory(), device=FakeDevice(), context_builder=builder)

    import asyncio
    # lock door should trigger confirmation → force anchor update
    result = asyncio.get_event_loop().run_until_complete(
        svc.handle(intent_text="请帮我锁门", user_id=["u1"], memory_domain="home", run_id="r1")
    )
    assert result.status == "awaiting_confirmation"
    # Anchor should exist for domain 'home'
    assert builder.anchors.get("home") is not None

