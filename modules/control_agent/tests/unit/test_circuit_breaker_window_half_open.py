from __future__ import annotations

from typing import Optional, List


def test_circuit_breaker_open_and_half_open_probe() -> None:
    from control_agent.application.executor import ExecutionOrchestrator
    from control_agent.application.reliability.health import TargetHealthStore
    from control_agent.ports.device_port import DevicePort, DeviceResult
    import asyncio

    # controllable clock
    t = 0.0
    def now():
        return t

    store = TargetHealthStore(failure_rate_threshold=0.5, window_sec=10, half_open_after_sec=1, now_fn=now)

    class Flaky(DevicePort):  # type: ignore[misc]
        def __init__(self) -> None:
            self.calls: List[str] = []
            self.fail = True

        async def execute(self, action):  # noqa: ANN001
            self.calls.append(action.action_id)
            if self.fail:
                raise RuntimeError("boom")
            return DeviceResult(action_id=action.action_id, status="success")

        async def get_status(self, target):  # noqa: ANN001
            return {}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    from control_agent.domain.models import Action, ExecutionPlan
    def plan_for(ids: List[str]):
        return ExecutionPlan(plan_id="p", actions=[Action(action_id=i, name="n", target="light.default") for i in ids])

    dev = Flaky()
    orch = ExecutionOrchestrator(device_port=dev, health_store=store, max_parallel_per_layer=1, max_parallel_per_target=1)

    async def run(ids: List[str]):
        return await orch.execute(plan_for(ids))

    # two failures to open circuit
    asyncio.get_event_loop().run_until_complete(run(["a1"]))
    t += 0.1
    asyncio.get_event_loop().run_until_complete(run(["a2"]))
    # third within window should be skipped (circuit_open)
    t += 0.1
    res = asyncio.get_event_loop().run_until_complete(run(["a3"]))
    assert res[0].status == "error" and "circuit_open" in (res[0].error_message or "")

    # advance to half-open time and allow probe
    t += 1.0
    # make device succeed, probe should close circuit
    dev.fail = False
    res2 = asyncio.get_event_loop().run_until_complete(run(["a4"]))
    assert res2[0].status == "success"

    # after success, calls should go through again
    res3 = asyncio.get_event_loop().run_until_complete(run(["a5"]))
    assert res3[0].status == "success"

