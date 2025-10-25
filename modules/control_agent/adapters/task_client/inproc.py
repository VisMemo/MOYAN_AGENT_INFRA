from __future__ import annotations

import asyncio
import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable, Dict, Optional

from control_agent.adapters.task_client.base import TaskClient
from control_agent.types.task import TaskHandle, TaskRequest, TaskResult


class InprocTaskClient(TaskClient):
    """A minimal in-process TaskClient using a thread pool.

    This implementation is intended for local development and unit tests only.
    It executes registered tool callables in a background thread to avoid
    blocking the orchestrator's event loop. Replace with a real worker-backed
    implementation (Celery/Ray/etc.) for production.
    """

    def __init__(self, registry: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]], max_workers: int = 4) -> None:
        self._registry = registry
        self._pool = ThreadPoolExecutor(max_workers=max_workers)
        self._futures: Dict[str, asyncio.Future] = {}

    async def submit(self, req: TaskRequest) -> TaskHandle:
        tool = self._registry.get(req.tool_name)
        if not tool:
            # Immediately return an error future
            loop = asyncio.get_running_loop()
            fut = loop.create_future()
            fut.set_result(TaskResult(status="error", error=f"unknown tool: {req.tool_name}", tool_name=req.tool_name))
            job_id = f"err-{uuid.uuid4()}"
            self._futures[job_id] = fut
            return TaskHandle(job_id=job_id)

        def _run() -> TaskResult:
            start = time.time()
            try:
                output = tool(req.args)
                # ensure JSON-serializable
                json.dumps(output)
                return TaskResult(
                    status="success",
                    output=output,
                    started_at=start,
                    finished_at=time.time(),
                    tool_name=req.tool_name,
                )
            except Exception as e:  # noqa: BLE001
                return TaskResult(
                    status="error",
                    error=str(e),
                    started_at=start,
                    finished_at=time.time(),
                    tool_name=req.tool_name,
                )

        loop = asyncio.get_running_loop()
        job_id = str(uuid.uuid4())
        fut = loop.run_in_executor(self._pool, _run)
        self._futures[job_id] = asyncio.ensure_future(fut)
        return TaskHandle(job_id=job_id)

    async def wait(self, handle: TaskHandle, timeout_seconds: Optional[int] = None) -> TaskResult:
        fut = self._futures.get(handle.job_id)
        if fut is None:
            return TaskResult(status="error", error=f"invalid job_id: {handle.job_id}")
        try:
            return await asyncio.wait_for(fut, timeout=timeout_seconds)
        except asyncio.TimeoutError:
            return TaskResult(status="timeout", error="task timed out")
