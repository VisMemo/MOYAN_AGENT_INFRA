from __future__ import annotations

from typing import Any, Dict, List, Optional

from control_agent.observability.context_metrics import (
    reset_metrics,
    get_metrics,
    RETRIEVAL_CARD_BYTES,
    TAIL_HISTORY_N_EFFECTIVE,
    CONTEXT_COMPACTIONS_TOTAL,
)


def test_observability_retrieval_card_and_tail_gauge() -> None:
    from control_agent.application.context.builder import ContextBuilder
    from control_agent.types.policy import ModePolicy
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult

    reset_metrics()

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
        tail_history_n=3,
    )

    builder = ContextBuilder()
    history = [
        {"role": "user", "content": "u1"},
        {"role": "assistant", "content": "a1"},
        {"role": "user", "content": "u2"},
        {"role": "assistant", "content": "a2"},
    ]

    import asyncio
    _ = asyncio.get_event_loop().run_until_complete(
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

    m = get_metrics()
    hist = m.get_hist(RETRIEVAL_CARD_BYTES)
    assert hist["count"] >= 1.0 and hist["sum"] > 0.0
    gauge = m.get_gauge(TAIL_HISTORY_N_EFFECTIVE)
    assert gauge == float(policy.tail_history_n)


def test_observability_compactions_counter() -> None:
    from control_agent.application.context.sliding_window import SlidingWindow, WindowConfig

    reset_metrics()
    cfg = WindowConfig(
        max_text_chars=60,
        preserve_last_k_full=1,
        min_compress_chars=20,
        add_truncation_notice=True,
    )
    sw = SlidingWindow(config=cfg)

    long = "z" * 120
    msgs = [
        {"role": "user", "content": long},
        {"role": "assistant", "content": long},
        {"role": "user", "content": long},  # preserved
    ]

    import asyncio
    _ = asyncio.get_event_loop().run_until_complete(sw.apply(msgs))

    m = get_metrics()
    cnt = m.get_counter(CONTEXT_COMPACTIONS_TOTAL)
    assert cnt >= 1

