from __future__ import annotations

from typing import Any, Dict, List, Optional


def test_context_builder_disables_textual_memory_hint() -> None:
    from control_agent.application.context.builder import ContextBuilder
    from control_agent.types.policy import ModePolicy
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    import json

    class FakeMemory(MemoryPort):  # type: ignore[misc]
        async def search(self, query: str, *, topk: int = 10, filters: Optional[SearchFilters] = None, expand_graph: bool = True, threshold: Optional[float] = None) -> SearchResult:  # noqa: E501
            return SearchResult(hits=[], neighbors={}, hints="固定提示", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True) -> str:  # pragma: no cover
            return "v1"

        async def update(self, entries) -> str:  # pragma: no cover
            return "v1"

        async def delete(self, entry_ids) -> str:  # pragma: no cover
            return "v1"

        async def link(self, edges) -> str:  # pragma: no cover
            return "v1"

    policy = ModePolicy(
        enable_retrieval=True,
        enable_plan=True,
        enable_risk=True,
        require_confirmation=True,
        enable_execute=True,
        enable_concurrency=False,
        tools=["DevicePort", "MemoryPort"],
        tool_choice="auto",
        tail_history_n=2,
    )

    builder = ContextBuilder()
    builder.include_textual_memory_hint = False

    import asyncio
    messages = asyncio.get_event_loop().run_until_complete(
        builder.build(
            intent_text="x",
            user_id=["u"],
            memory_port=FakeMemory(),
            memory_domain="home",
            run_id="r1",
            history=[],
            policy=policy,
        )
    )

    # 没有文本形式“相关记忆: ...”
    system_msgs = [m["content"] for m in messages if m.get("role") == "system"]
    assert not any("相关记忆:" in c for c in system_msgs)
    # 仍保留 JSON 单卡片 One-Card
    json_cards = [c for c in system_msgs if isinstance(c, str) and c.startswith("{")]
    assert len(json_cards) >= 1
    parsed = json.loads(json_cards[0])
    assert "context_card" in parsed
    assert parsed["context_card"]["highlights"] == ["固定提示"]

