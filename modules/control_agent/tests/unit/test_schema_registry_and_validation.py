from __future__ import annotations


def test_schema_registry_adapt_device_execute_v1_to_v1_1() -> None:
    from control_agent.contracts.registry import _adapt_device_execute_v1_to_v1_1

    old = {"action_id": "a1", "name": "turn_on", "target": "light.living_room", "params": {}}
    adapted = _adapt_device_execute_v1_to_v1_1(dict(old), "1.0", "1.1")
    assert adapted["timeout_ms"] == 30000


def test_orchestrator_schema_validation_rejects_small_timeout() -> None:
    from control_agent.application.executor import ExecutionOrchestrator
    from control_agent.ports.device_port import DevicePort, DeviceResult
    from control_agent.domain.models import Action, ExecutionPlan
    import asyncio

    class DummyDev(DevicePort):  # type: ignore[misc]
        async def execute(self, action):  # noqa: ANN001
            return DeviceResult(action_id=action.action_id, status="success")

        async def get_status(self, target):  # noqa: ANN001
            return {}

        async def list_devices(self):  # noqa: ANN001
            return []

        async def execute_many(self, actions):  # noqa: ANN001
            return [await self.execute(a) for a in actions]

    a = Action(action_id="x", name="noop", target="t", timeout_ms=500)
    plan = ExecutionPlan(plan_id="p", actions=[a])
    orch = ExecutionOrchestrator(device_port=DummyDev(), max_parallel_per_layer=1)
    res = asyncio.get_event_loop().run_until_complete(orch.execute(plan))
    assert res[0].status == "error"
    assert "timeout_ms" in (res[0].error_message or "")

