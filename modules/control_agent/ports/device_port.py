from __future__ import annotations

"""DevicePort protocol (stable contract)."""

from typing import Protocol, Optional, Dict, Any, List
from ..domain.models import Action
from pydantic import BaseModel


class DeviceResult(BaseModel):
    action_id: str
    status: str
    error_message: str | None = None
    execution_time_ms: int | None = None
    raw: Optional[Dict[str, Any]] = None


class DevicePort(Protocol):
    async def execute(self, action: Action) -> DeviceResult:
        ...

    async def get_status(self, target: str) -> dict:
        ...

    async def list_devices(self) -> list[dict]:
        ...

    async def execute_many(self, actions: List[Action]) -> List[DeviceResult]:
        ...
