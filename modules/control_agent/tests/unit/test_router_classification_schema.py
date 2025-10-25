from __future__ import annotations

from typing import Any, Dict, List


def test_router_classification_with_parsed_payload() -> None:
    from control_agent.application.router import Router
    from control_agent.ports.llm_port import LLMPort

    class FakeLLM(LLMPort):  # type: ignore[misc]
        async def chat(self, messages: List[Dict[str, Any]], tools=None, response_format=None):  # noqa: ANN001
            return {"content": "", "parsed": {"route": "tool", "confidence": 0.8}}

    router = Router(llm=FakeLLM())
    import asyncio
    route = asyncio.get_event_loop().run_until_complete(router.classify("打开客厅的灯"))
    assert route == "tool"


def test_router_low_confidence_falls_back_to_heuristic() -> None:
    from control_agent.application.router import Router
    from control_agent.ports.llm_port import LLMPort

    class FakeLLM(LLMPort):  # type: ignore[misc]
        async def chat(self, messages, tools=None, response_format=None):  # noqa: ANN001
            return {"content": '{"route":"complex","confidence":0.2}'}

    # min_confidence 0.7 forces fallback
    router = Router(llm=FakeLLM(), min_confidence=0.7)
    import asyncio
    # Heuristic on this text should be 'tool'
    route = asyncio.get_event_loop().run_until_complete(router.classify("打开客厅的灯"))
    assert route == "tool"


def test_router_invalid_json_fallback() -> None:
    from control_agent.application.router import Router
    from control_agent.ports.llm_port import LLMPort

    class FakeLLM(LLMPort):  # type: ignore[misc]
        async def chat(self, messages, tools=None, response_format=None):  # noqa: ANN001
            return {"content": "nonsense not json"}

    router = Router(llm=FakeLLM())
    import asyncio
    route = asyncio.get_event_loop().run_until_complete(router.classify("晚安模式，安排睡觉"))
    assert route == "complex"

