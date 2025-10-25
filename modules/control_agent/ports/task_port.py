from __future__ import annotations

"""TaskPort protocol (stable contract) — execution offloading."""

from typing import Optional, Protocol
from control_agent.types.task import (
    TaskHandle,
    TaskRequest,
    TaskResult,
)


class TaskPort(Protocol):
    async def submit(self, req: TaskRequest) -> TaskHandle:
        ...

    async def wait(self, handle: TaskHandle, timeout_seconds: Optional[int] = None) -> TaskResult:
        ...
