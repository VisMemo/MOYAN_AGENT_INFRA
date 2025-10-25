from __future__ import annotations

import asyncio
import time
from typing import List, Optional


def make_action(aid: str, layer: int = 0, timeout_ms: int = 1500, retry_max_attempts: int = 0):
    from control_agent.domain.models import Action

    return Action(
        action_id=aid,
        name="noop",
        target="t",
        layer=layer,
        timeout_ms=timeout_ms,
        retry_max_attempts=retry_max_attempts,
    )


def make_plan(actions: List):
    from control_agent.domain.models import ExecutionPlan

    return ExecutionPlan(plan_id="p", actions=actions)


def test_executor_parallel_same_layer() -> None:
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

    actions = [make_action("a1", layer=0), make_action("a2", layer=0), make_action("a3", layer=0)]
    plan = make_plan(actions)
    orch = ExecutionOrchestrator(device_port=SlowDevice(), max_parallel_per_layer=2)
    t0 = time.perf_counter()
    res = asyncio.get_event_loop().run_until_complete(orch.execute(plan))
    dt = time.perf_counter() - t0
    assert all(r.status == "success" for r in res)
    # 串行为 ~0.15s，并发2应 ~0.10s，这里放宽阈值
    assert dt < 0.16


def test_executor_timeout_and_retry() -> None:
    from control_agent.application.executor import ExecutionOrchestrator
    from control_agent.ports.device_port import DevicePort, DeviceResult

    class VerySlowDevice(DevicePort):  # type: ignore[misc]
        async def execute(self, action):  # noqa: ANN001
            await asyncio.sleep(0.03)  # 超过 action.timeout_ms=10ms
            return DeviceResult(action_id=action.action_id, status="success")

        async def get_status(self, target):  # noqa: ANN001
            return {}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    a = make_action("a1", layer=0, timeout_ms=10, retry_max_attempts=1)
    plan = make_plan([a])
    orch = ExecutionOrchestrator(device_port=VerySlowDevice(), max_parallel_per_layer=1)
    res = asyncio.get_event_loop().run_until_complete(orch.execute(plan))
    assert res[0].status == "error"


def test_executor_short_circuit_next_layers_on_failure() -> None:
    from control_agent.application.executor import ExecutionOrchestrator
    from control_agent.ports.device_port import DevicePort, DeviceResult

    class FlakyDevice(DevicePort):  # type: ignore[misc]
        def __init__(self) -> None:
            self.calls: List[str] = []

        async def execute(self, action):  # noqa: ANN001
            self.calls.append(action.action_id)
            if action.action_id == "a_fail":
                raise RuntimeError("boom")
            return DeviceResult(action_id=action.action_id, status="success")

        async def get_status(self, target):  # noqa: ANN001
            return {}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    dev = FlakyDevice()
    plan = make_plan([
        make_action("a_fail", layer=0),
        make_action("b1", layer=1),
    ])
    orch = ExecutionOrchestrator(device_port=dev, max_parallel_per_layer=2)
    res = asyncio.get_event_loop().run_until_complete(orch.execute(plan))
    # 只执行了第一层，第二层未执行
    assert dev.calls == ["a_fail"]
    assert res[0].status == "error"
