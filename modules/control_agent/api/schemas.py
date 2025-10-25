from __future__ import annotations

"""Pydantic schemas bridging HTTP layer and domain models (skeleton)."""

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ControlRequest(BaseModel):
    user_id: List[str] = Field(default_factory=list)
    memory_domain: Optional[str] = None
    run_id: Optional[str] = None
    intent_text: str
    params: Dict[str, Any] = Field(default_factory=dict)


class ConfirmationResponseIn(BaseModel):
    request_id: str
    approved: bool
    reason: Optional[str] = None

