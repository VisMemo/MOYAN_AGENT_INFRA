from __future__ import annotations

from typing import Optional, Any, Dict, List
import json


def test_llm_direct_answer_in_simple_mode() -> None:
    from control_agent.application import state_machine
    from control_agent.application.router import Router
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    from control_agent.ports.device_port import DevicePort, DeviceResult
    from control_agent.ports.llm_port import LLMPort

    class FakeMemory(MemoryPort):  # type: ignore[misc]
        async def search(self, query, *, topk=10, filters: Optional[SearchFilters] = None, expand_graph=True, threshold=None):  # noqa: ANN001,E501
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

    class FakeLLM(LLMPort):  # type: ignore[misc]
        async def chat(self, messages: List[Dict[str, Any]], tools=None, response_format=None):  # noqa: ANN001
            return {"content": "OK"}

    session = {
        "user_id": ["u1"],
        "memory_domain": "home",
        "run_id": "r1",
        "intent_text": "这是什么?",  # heuristic simple
    }
    ctx = {
        "memory_port": FakeMemory(),
        "device_port": DummyDev(),
        "router": Router(llm=None),
        "context_builder": None,
        "llm_port": FakeLLM(),
    }

    import asyncio
    res = asyncio.get_event_loop().run_until_complete(state_machine.run(session, ctx))
    assert res.status == "success"
    assert res.message == "OK"


def test_llm_plan_and_execute_in_complex_mode() -> None:
    from control_agent.application import state_machine
    from control_agent.application.router import Router
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    from control_agent.ports.device_port import DevicePort, DeviceResult
    from control_agent.ports.llm_port import LLMPort

    class FakeMemory(MemoryPort):  # type: ignore[misc]
        async def search(self, query, *, topk=10, filters: Optional[SearchFilters] = None, expand_graph=True, threshold=None):  # noqa: ANN001,E501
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

    class FakeLLM(LLMPort):  # type: ignore[misc]
        async def chat(self, messages: List[Dict[str, Any]], tools=None, response_format=None):  # noqa: ANN001
            payload = {"actions": [{"name": "turn_on", "target": "light.living_room", "layer": 0}]}
            return {"content": json.dumps(payload), "parsed": payload}

    session = {
        "user_id": ["u1"],
        "memory_domain": "home",
        "run_id": "r1",
        "intent_text": "晚安模式，安排睡觉",  # heuristic complex
    }
    ctx = {
        "memory_port": FakeMemory(),
        "device_port": DummyDev(),
        "router": Router(llm=None),
        "context_builder": None,
        "llm_port": FakeLLM(),
    }

    import asyncio
    res = asyncio.get_event_loop().run_until_complete(state_machine.run(session, ctx))
    assert res.status == "success"
    assert res.plan is not None
    assert any(a.name == "turn_on" for a in res.plan.actions)

