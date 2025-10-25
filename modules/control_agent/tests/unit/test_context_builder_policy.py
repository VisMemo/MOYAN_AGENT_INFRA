from __future__ import annotations

from typing import Any, Dict, List, Optional


def test_context_builder_respects_tail_history_n() -> None:
    from control_agent.application.context.builder import ContextBuilder
    from control_agent.types.policy import ModePolicy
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

    # 历史 6 条
    history: List[Dict[str, Any]] = [
        {"role": "user", "content": f"u{i}"} if i % 2 == 0 else {"role": "assistant", "content": f"a{i}"}
        for i in range(6)
    ]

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
    import asyncio
    messages = asyncio.get_event_loop().run_until_complete(
        builder.build(
            intent_text="x",
            user_id=["u"],
            memory_port=FakeMemory(),
            memory_domain="home",
            run_id="r1",
            history=history,
            policy=policy,
        )
    )

    # 期望最后的对话条目只包含最近2条
    # messages 前端包含 system 记忆条，末尾应是被裁剪的两条历史
    # 提取非 system 的消息
    non_system = [m for m in messages if m.get("role") != "system"]
    assert len(non_system) == 2
    assert non_system[0]["content"] == history[-2]["content"]
    assert non_system[1]["content"] == history[-1]["content"]


def test_context_builder_injects_one_card_when_enabled() -> None:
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

    # 存在一条 JSON 单卡片（One-Card），不强制要求文本提示
    system_msgs = [m["content"] for m in messages if m.get("role") == "system"]
    json_cards = [c for c in system_msgs if isinstance(c, str) and c.startswith("{")]
    assert len(json_cards) >= 1
    parsed = json.loads(json_cards[0])
    assert "context_card" in parsed
    assert parsed["context_card"]["highlights"] == ["固定提示"]
