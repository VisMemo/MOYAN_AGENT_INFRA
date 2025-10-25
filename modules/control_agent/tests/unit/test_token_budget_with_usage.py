from __future__ import annotations


def test_token_budget_uses_llm_usage_and_blocks() -> None:
    from control_agent.application import state_machine
    from control_agent.application.router import Router
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    from control_agent.ports.device_port import DevicePort, DeviceResult
    from control_agent.ports.llm_port import LLMPort

    class DummyMem(MemoryPort):  # type: ignore[misc]
        async def search(self, query, *, topk=10, filters: SearchFilters | None = None, expand_graph=True, threshold=None):  # noqa: ANN001,E501
            return SearchResult(hits=[], neighbors={}, hints="", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True):
            return "v1"

        async def update(self, entries):
            return "v1"

        async def delete(self, entry_ids):
            return "v1"

        async def link(self, edges):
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
        def __init__(self, tokens: int) -> None:
            self.tokens = tokens

        async def chat(self, messages, tools=None, response_format=None):  # noqa: ANN001
            return {"content": '{"actions":[{"name":"turn_on","target":"light.living_room","layer":0}]}', "usage": {"total_tokens": self.tokens}}

    session = {"user_id": ["u"], "memory_domain": "home", "run_id": "r", "intent_text": "晚安模式，安排睡觉"}
    # Gate small tokens
    ctx = {"memory_port": DummyMem(), "device_port": DummyDev(), "router": Router(llm=None), "llm_port": FakeLLM(tokens=5000), "config": {"execution": {"budget": {"max_cost_tokens": 1000}}}}

    import asyncio
    res = asyncio.get_event_loop().run_until_complete(state_machine.run(session, ctx))
    assert res.status == "failed" and "tokens" in (res.message or "")

    # Now allow larger budget
    ctx["llm_port"] = FakeLLM(tokens=200)
    res2 = asyncio.get_event_loop().run_until_complete(state_machine.run(session, ctx))
    assert res2.status in {"success", "awaiting_confirmation"}

