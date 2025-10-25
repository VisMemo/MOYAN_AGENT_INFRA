from __future__ import annotations

"""验证顶层导出与模型形状（modules 布局 + 绝对导入）。"""


def test_models_and_ports_signatures() -> None:
    from control_agent import (  # noqa: F401
        ExecutionPlan,
        Action,
        ControlResult,
        ConfirmationRequest,
        ConfirmationResponse,
        RiskAssessment,
        DeviceResult,
    )

    # Action defaults
    a = Action(action_id="a1", name="turn_on", target="light.living_room")
    assert a.timeout_ms > 0
    assert a.retry_max_attempts >= 0

    # ExecutionPlan fields
    plan = ExecutionPlan(plan_id="p1", actions=[a])
    assert plan.version == "1.0"
    assert isinstance(plan.actions, list)

    # RiskAssessment + Confirmation
    ra = RiskAssessment(level="low")
    cr = ConfirmationRequest(request_id="r1", summary="s", plan=plan, factors=ra.factors)
    resp = ConfirmationResponse(request_id=cr.request_id, approved=True)
    assert resp.approved is True

    # ControlResult waiting confirmation
    crs = ControlResult(status="awaiting_confirmation", confirmation_request=cr)
    assert crs.confirmation_request is not None


def test_ports_device_result_shape() -> None:
    from control_agent import DeviceResult  # noqa: F401

    r = DeviceResult(action_id="a1", status="success", execution_time_ms=10)
    assert r.status == "success"
