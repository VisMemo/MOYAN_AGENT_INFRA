from __future__ import annotations

"""Domain data models (Pydantic) used across the control flow."""

from typing import Any, Dict, List, Literal, Optional, Tuple
from pydantic import BaseModel, Field, ConfigDict
from datetime import datetime, timezone


class Action(BaseModel):
    action_id: str
    name: str
    target: str
    params: Dict[str, Any] = Field(default_factory=dict)
    depends_on: List[str] = Field(default_factory=list)
    layer: int = 0
    timeout_ms: int = 5000
    retry_max_attempts: int = 2
    idempotency_key: Optional[str] = None
    description: Optional[str] = None
    category: Optional[str] = None  # e.g., "device", "memory", "report"


class ExecutionPlan(BaseModel):
    plan_id: str
    version: str = "1.0"
    actions: List[Action]
    metadata: Dict[str, Any] = Field(default_factory=dict)
    estimated_time_ms: Optional[int] = None
    planner: Optional[str] = None  # e.g., "rule", "llm"
    dag_edges: List[Tuple[str, str]] = Field(default_factory=list)  # (from_action_id, to_action_id)


class RiskFactor(BaseModel):
    code: str
    message: str
    severity: Literal["low", "medium", "high"]
    action_id: Optional[str] = None


class RiskAssessment(BaseModel):
    level: Literal["low", "medium", "high"]
    requires_confirmation: bool = False
    factors: List[RiskFactor] = Field(default_factory=list)
    policy_notes: Optional[str] = None


class ConfirmationRequest(BaseModel):
    request_id: str
    summary: str
    plan: ExecutionPlan
    factors: List[RiskFactor] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    expires_at: Optional[datetime] = None


class ConfirmationResponse(BaseModel):
    request_id: str
    approved: bool
    reason: Optional[str] = None
    user_id: Optional[str] = None
    responded_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class ControlResult(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    
    status: Literal["success", "failed", "pending", "awaiting_confirmation"]
    message: Optional[str] = None
    plan: Optional[ExecutionPlan] = None
    confirmation_request: Optional[ConfirmationRequest] = None
    error: Optional[str] = None
    trace_id: Optional[str] = None
    request_id: Optional[str] = None
