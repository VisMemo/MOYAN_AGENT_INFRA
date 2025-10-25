from __future__ import annotations

from typing import Any, Dict, List, Optional


def test_router_classification_heuristic_fallback() -> None:
    from control_agent.application.router import Router

    router = Router(llm=None)
    import asyncio
    res1 = router._classify_heuristic("帮我查询客厅灯状态")
    res2 = router._classify_heuristic("把客厅灯打开并调亮")
    res3 = router._classify_heuristic("晚安模式，安排睡觉")
    assert res1 == "simple"
    assert res2 == "tool"
    assert res3 == "complex"


def test_router_classification_with_llm() -> None:
    from control_agent.application.router import Router
    from control_agent.ports.llm_port import LLMPort

    class FakeLLM(LLMPort):  # type: ignore[misc]
        async def chat(self, messages, tools=None, response_format=None):  # noqa: ANN001
            # 固定返回 JSON，模拟 complex
            return {"content": '{"route":"complex","confidence":0.92}'}

    router = Router(llm=FakeLLM())
    import asyncio
    result = asyncio.get_event_loop().run_until_complete(router.classify("晚安模式帮我安排睡觉"))
    assert result == "complex"


def test_context_builder_three_keys_and_hints() -> None:
    from control_agent.application.context.builder import ContextBuilder
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult

    # Fake MemoryPort for test
    class FakeMemory(MemoryPort):  # type: ignore[misc]
        def __init__(self) -> None:
            self.last_filters: Optional[SearchFilters] = None
            self.last_query: Optional[str] = None

        async def search(self, query: str, *, topk: int = 10, filters: Optional[SearchFilters] = None, expand_graph: bool = True, threshold: Optional[float] = None) -> SearchResult:  # noqa: E501
            self.last_query = query
            self.last_filters = filters
            return SearchResult(hits=[], neighbors={}, hints="过去一周你经常在23点后锁门", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True) -> str:  # pragma: no cover - not used
            return "v1"

        async def update(self, entries) -> str:  # pragma: no cover - not used
            return "v1"

        async def delete(self, entry_ids) -> str:  # pragma: no cover - not used
            return "v1"

        async def link(self, edges) -> str:  # pragma: no cover - not used
            return "v1"

    fake = FakeMemory()
    builder = ContextBuilder(max_tokens=8000)

    history: List[Dict[str, Any]] = [
        {"role": "user", "content": "晚上帮我检查门窗是否关闭"},
        {"role": "assistant", "content": "好的，我来查看"},
    ]

    import asyncio
    messages = asyncio.get_event_loop().run_until_complete(
        builder.build(
            intent_text="锁门",
            user_id=["u1"],
            memory_port=fake,
            memory_domain="home",
            run_id="r1",
            history=history,
        )
    )

    # 三键应正确传入
    assert fake.last_filters is not None
    assert fake.last_filters.user_id == ["u1"]
    assert fake.last_filters.memory_domain == "home"
    assert fake.last_filters.run_id == "r1"

    # 返回消息应包含记忆 One-Card 与历史
    import json
    system_contents = [m.get("content", "") for m in messages if m.get("role") == "system"]
    json_cards = [c for c in system_contents if isinstance(c, str) and c.startswith('{')]
    assert json_cards, "should contain JSON one-card"
    parsed = json.loads(json_cards[0])
    assert "context_card" in parsed
    assert parsed["context_card"]["highlights"] == ["过去一周你经常在23点后锁门"]
    assert any(m.get("role") == "user" for m in messages)
