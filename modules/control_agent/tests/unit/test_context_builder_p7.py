from __future__ import annotations

from typing import Any, Dict, List, Optional


def test_domain_plugin_tail_injection_guard() -> None:
    from control_agent.application.context.builder import ContextBuilder
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult

    class FakeMemory(MemoryPort):  # type: ignore[misc]
        async def search(self, query: str, *, topk: int = 10, filters: Optional[SearchFilters] = None, expand_graph: bool = True, threshold: Optional[float] = None) -> SearchResult:  # noqa: E501
            return SearchResult(hits=[], neighbors={}, hints="", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True) -> str:  # pragma: no cover
            return "v1"

        async def update(self, entries) -> str:  # pragma: no cover
            return "v1"

        async def delete(self, entry_ids) -> str:  # pragma: no cover
            return "v1"

        async def link(self, edges) -> str:  # pragma: no cover
            return "v1"

    class FakePlugin:
        async def tail_injection(self, session: Dict[str, Any], ctx: Dict[str, Any]) -> List[Dict[str, Any]]:  # noqa: ANN001
            return [
                {"role": "system", "content": "ok-tail"},
                {"role": "system", "content": "bad-prefix", "meta": {"segment": "prefix"}},
            ]

    builder = ContextBuilder()
    import asyncio
    msgs = asyncio.get_event_loop().run_until_complete(
        builder.build(
            intent_text="x",
            user_id=["u"],
            memory_port=FakeMemory(),
            domain_plugin=FakePlugin(),
        )
    )
    contents = [m.get("content") for m in msgs]
    assert "ok-tail" in contents
    assert "bad-prefix" not in contents


def test_state_anchor_injection() -> None:
    from control_agent.application.context.builder import ContextBuilder
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    import json

    class FakeMemory(MemoryPort):  # type: ignore[misc]
        async def search(self, query: str, *, topk: int = 10, filters: Optional[SearchFilters] = None, expand_graph: bool = True, threshold: Optional[float] = None) -> SearchResult:  # noqa: E501
            return SearchResult(hits=[], neighbors={}, hints="", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True) -> str:
            return "v1"

        async def update(self, entries) -> str:
            return "v1"

        async def delete(self, entry_ids) -> str:
            return "v1"

        async def link(self, edges) -> str:
            return "v1"

    b = ContextBuilder()
    b.anchors.set("home", {"devices": {"light": "on"}})

    import asyncio
    msgs = asyncio.get_event_loop().run_until_complete(
        b.build(
            intent_text="x",
            user_id=["u"],
            memory_port=FakeMemory(),
            agent_domain="home",
        )
    )
    # first system message should be a state_anchor card
    sys_msgs = [m for m in msgs if m.get("role") == "system"]
    assert any("state_anchor" in (json.loads(m["content"]).keys()) for m in sys_msgs if m["content"].startswith("{"))

