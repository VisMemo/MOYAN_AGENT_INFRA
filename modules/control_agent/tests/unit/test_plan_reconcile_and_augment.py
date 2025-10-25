from __future__ import annotations


def test_reconcile_flip_and_augment() -> None:
    from control_agent.application.llm_planner import reconcile_and_augment_plan
    from control_agent.domain.models import ExecutionPlan, Action

    # LLM produced wrong polarity and missed lock/camera actions
    plan = ExecutionPlan(plan_id="p", actions=[Action(action_id="a1", name="turn_on", target="light.living_room")])
    text = "我要出门了，请帮我关闭客厅的灯，锁上前门，并打开门口的摄像头监控"
    out = reconcile_and_augment_plan(text, plan)
    names = {(a.name, a.target.split(".")[0]) for a in out.actions}
    assert ("turn_off", "light") in names
    assert ("lock", "lock") in names
    assert any(a.target.startswith("camera") for a in out.actions)

