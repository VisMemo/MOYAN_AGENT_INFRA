from __future__ import annotations

"""Confirmation request/response application (skeleton, pure functions)."""

from control_agent.domain.models import (
    ConfirmationRequest,
    ConfirmationResponse,
    ExecutionPlan,
)


def build_request(plan: ExecutionPlan, factors: list) -> ConfirmationRequest:  # noqa: ANN001 - factors simplified in skeleton
    summary = "即将执行以下动作: " + ", ".join([f"{a.name}({a.target})" for a in plan.actions])
    return ConfirmationRequest(request_id="req-0", summary=summary, plan=plan, factors=factors)


def apply_response(plan: ExecutionPlan, resp: ConfirmationResponse) -> dict:
    return {"decision": "approved" if resp.approved else "rejected", "reason": resp.reason}
