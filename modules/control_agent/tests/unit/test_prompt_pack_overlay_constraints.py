from __future__ import annotations


def render_prefix(route: str) -> str:
    from control_agent.application.context.builder import ContextBuilder
    from control_agent.types.policy import build_mode_policy_for_route, PromptPack
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult

    class DummyMem(MemoryPort):  # type: ignore[misc]
        async def search(self, query: str, *, topk: int = 10, filters: SearchFilters | None = None, expand_graph: bool = True, threshold: float | None = None) -> SearchResult:  # noqa: E501
            return SearchResult(hits=[], neighbors={}, hints="", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True):  # pragma: no cover
            return "v1"

        async def update(self, entries):  # pragma: no cover
            return "v1"

        async def delete(self, entry_ids):  # pragma: no cover
            return "v1"

        async def link(self, edges):  # pragma: no cover
            return "v1"

    policy = build_mode_policy_for_route(route)
    prompts = PromptPack(base_pack="base", overlay=route)
    builder = ContextBuilder()
    import asyncio
    msgs = asyncio.get_event_loop().run_until_complete(
        builder.build(
            intent_text="x",
            user_id=["u"],
            memory_port=DummyMem(),
            policy=policy,
            prompts=prompts,
            agent_domain="home",
        )
    )
    for m in msgs:
        c = m.get("content", "")
        if isinstance(c, str) and c.startswith("## Base System\n"):
            return c
    return ""


def test_simple_overlay_has_no_tools_and_response_template() -> None:
    p = render_prefix("simple")
    assert "## Mode Overlay: simple" in p
    assert "Tool Constraints\nTool Constraints: none" in p
    assert "## Response Format\nReturn JSON with keys: answer" in p


def test_tool_overlay_has_function_calling_allowed() -> None:
    p = render_prefix("tool")
    assert "## Mode Overlay: tool" in p
    assert "Tool Constraints\nTool Constraints: function_calling=allowed" in p


def test_complex_overlay_has_plan_json_fields() -> None:
    p = render_prefix("complex")
    assert "## Mode Overlay: complex" in p
    assert "Plan JSON fields: plan_id, actions[]" in p

