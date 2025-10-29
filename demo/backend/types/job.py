from __future__ import annotations

from typing import Any, Dict, Optional
from pydantic import BaseModel


class JobCreateResp(BaseModel):
    job_id: str


class JobStatusResp(BaseModel):
    job_id: str
    status: str
    progress: int
    current_step: Optional[str] = None
    metrics: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

