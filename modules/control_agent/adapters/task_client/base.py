from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from control_agent.types.task import TaskRequest, TaskHandle, TaskResult


class TaskClient(ABC):
    """Abstract task client for submitting heavy tool executions to workers.

    Production deployments should provide a concrete implementation backed by a
    queue/worker system (e.g., Celery, NATS, Ray). This base is intentionally
    minimal and focused on the control-plane contract.
    """

    @abstractmethod
    async def submit(self, req: TaskRequest) -> TaskHandle:
        """Submit a task and return a handle."""

    @abstractmethod
    async def wait(self, handle: TaskHandle, timeout_seconds: Optional[int] = None) -> TaskResult:
        """Wait for task completion and return its result."""
