from __future__ import annotations


def test_state_anchor_summarizer_deterministic_order_independent() -> None:
    from control_agent.application.context.summarizer import build_state_snapshot
    from control_agent.domain.models import Action, ExecutionPlan

    plan = ExecutionPlan(plan_id="p", actions=[
        Action(action_id="a1", name="turn_on", target="light.living_room"),
        Action(action_id="a2", name="turn_on", target="tv.default"),
    ])

    class R:
        def __init__(self, action_id: str, status: str):
            self.action_id = action_id
            self.status = status

    res1 = [R("a1", "success"), R("a2", "success")]
    res2 = [R("a2", "success"), R("a1", "success")]

    snap1 = build_state_snapshot(plan=plan, exec_results=res1, prev_snapshot=None, policy=None, requires_confirmation=False)
    snap2 = build_state_snapshot(plan=plan, exec_results=res2, prev_snapshot=None, policy=None, requires_confirmation=False)

    assert snap1 == snap2
    # devices include both light and tv with success counts
    devices = {d["device"]: d for d in snap1.get("devices", [])}
    assert devices.get("light") and devices.get("tv")
    assert devices["light"]["success"] == 1
    assert devices["tv"]["success"] == 1

