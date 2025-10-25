from __future__ import annotations

from typing import Optional


def build_messages(route: str):
    from control_agent.application.context.builder import ContextBuilder
    from control_agent.types.policy import build_mode_policy_for_route, PromptPack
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

    policy = build_mode_policy_for_route(route)
    prompts = PromptPack(base_pack="base", overlay=route)
    builder = ContextBuilder()
    import asyncio
    return asyncio.get_event_loop().run_until_complete(
        builder.build(
            intent_text="x",
            user_id=["u"],
            memory_port=FakeMemory(),
            policy=policy,
            prompts=prompts,
            agent_domain="home",
        )
    )


def get_prefix_content(msgs):
    sys_msgs = [m for m in msgs if m.get("role") == "system"]
    for m in sys_msgs:
        c = m.get("content", "")
        if isinstance(c, str) and c.startswith("## Base System\n"):
            return c
    return ""


def test_prefix_deterministic() -> None:
    msgs1 = build_messages("tool")
    msgs2 = build_messages("tool")
    p1 = get_prefix_content(msgs1)
    p2 = get_prefix_content(msgs2)
    assert p1 == p2 and p1.startswith("## Base System\n")


def test_overlay_differs_by_mode() -> None:
    msgs_s = build_messages("simple")
    msgs_c = build_messages("complex")
    p_s = get_prefix_content(msgs_s)
    p_c = get_prefix_content(msgs_c)
    assert "## Mode Overlay: simple" in p_s
    assert "## Mode Overlay: complex" in p_c
    assert p_s != p_c

