from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Optional


@dataclass
class TaskRequest:
    """A request to execute a heavy tool in an isolated worker.

    - tool_name: logical tool identifier (e.g., "video", "nl2sql", "code_interpreter").
    - args: JSON-serializable arguments for the tool.
    - timeout_seconds: hard timeout for execution.
    - trace_id/request_id/step_id: observability correlation keys.
    """

    tool_name: str
    args: Dict[str, Any]
    timeout_seconds: int = 300
    trace_id: Optional[str] = None
    request_id: Optional[str] = None
    step_id: Optional[str] = None


@dataclass
class TaskHandle:
    """Opaque handle to a submitted task."""

    job_id: str


@dataclass
class TaskResult:
    """Execution result returned by workers via TaskClient.wait().

    status: "success" | "timeout" | "error"
    output: optional JSON-serializable payload on success
    error: optional error message or code on failure
    started_at/finished_at: epoch seconds for basic timing
    tool_name: echo of the tool executed (for audit)
    """

    status: str
    output: Optional[Dict[str, Any]] = None
    error: Optional[str] = None
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    tool_name: Optional[str] = None

