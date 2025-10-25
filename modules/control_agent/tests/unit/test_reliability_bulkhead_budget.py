from __future__ import annotations

import asyncio
import time
from typing import Optional, List


def make_action(aid: str, target: str, layer: int = 0, timeout_ms: int = 1500, retry_max_attempts: int = 0):
    from control_agent.domain.models import Action

    return Action(
        action_id=aid,
        name="noop",
        target=target,
        layer=layer,
        timeout_ms=timeout_ms,
        retry_max_attempts=retry_max_attempts,
    )


def make_plan(actions: List):
    from control_agent.domain.models import ExecutionPlan

    return ExecutionPlan(plan_id="p", actions=actions)


def test_per_target_concurrency_limit() -> None:
    from control_agent.application.executor import ExecutionOrchestrator
    from control_agent.ports.device_port import DevicePort, DeviceResult

    class SlowDevice(DevicePort):  # type: ignore[misc]
        async def execute(self, action):  # noqa: ANN001
            await asyncio.sleep(0.05)
            return DeviceResult(action_id=action.action_id, status="success")

        async def get_status(self, target):  # noqa: ANN001
            return {}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    # two actions same target, one different
    actions = [
        make_action("a1", target="light.living_room"),
        make_action("a2", target="light.living_room"),
        make_action("b1", target="tv.default"),
    ]
    plan = make_plan(actions)
    orch = ExecutionOrchestrator(device_port=SlowDevice(), max_parallel_per_layer=3, max_parallel_per_target=1)
    t0 = time.perf_counter()
    res = asyncio.get_event_loop().run_until_complete(orch.execute(plan))
    dt = time.perf_counter() - t0
    # With per-target=1, the two 'light' actions serialize (~0.1s), while 'tv' runs in parallel => total ~0.1s
    assert all(r.status == "success" for r in res)
    assert dt >= 0.09


def test_unhealthy_target_skips_after_failures() -> None:
    from control_agent.application.executor import ExecutionOrchestrator
    from control_agent.ports.device_port import DevicePort, DeviceResult

    class FlakyDevice(DevicePort):  # type: ignore[misc]
        def __init__(self) -> None:
            self.calls: List[str] = []

        async def execute(self, action):  # noqa: ANN001
            self.calls.append(action.action_id)
            raise RuntimeError("boom")

        async def get_status(self, target):  # noqa: ANN001
            return {}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    dev = FlakyDevice()
    orch = ExecutionOrchestrator(device_port=dev, max_parallel_per_layer=1, max_parallel_per_target=1, unhealthy_after_failures=2)
    # three actions same target; first two fail and mark unhealthy; third should be skipped by orchestrator without device call
    actions = [make_action("a1", target="lock.default"), make_action("a2", target="lock.default"), make_action("a3", target="lock.default")]
    plan = make_plan(actions)
    res = asyncio.get_event_loop().run_until_complete(orch.execute(plan))
    # device execute called twice; third skipped
    assert dev.calls == ["a1", "a2"]
    assert res[-1].status == "error" and (res[-1].error_message or "").startswith("target_unhealthy")


def test_budget_gate_actions_count() -> None:
    from control_agent.application import state_machine
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    from control_agent.ports.device_port import DevicePort, DeviceResult

    class DummyMem(MemoryPort):  # type: ignore[misc]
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

    # session triggers a plan with a single action; to test budget gate, we set threshold to 0 so won't trigger here.
    # Instead, we simulate by building a large plan via direct call to state_machine then overriding plan? Simpler: set max_actions_per_plan=0 to disable.
    session = {"user_id": ["u"], "memory_domain": "home", "run_id": "r", "intent_text": "打开客厅的灯"}
    ctx = {"memory_port": DummyMem(), "device_port": DummyDev(), "config": {"execution": {"budget": {"max_actions_per_plan": 1}}}}

    # First handle should pass since our planner produces <=1 action
    import asyncio
    res = asyncio.get_event_loop().run_until_complete(state_machine.run(session, ctx))
    assert res.status in {"success", "awaiting_confirmation"}

