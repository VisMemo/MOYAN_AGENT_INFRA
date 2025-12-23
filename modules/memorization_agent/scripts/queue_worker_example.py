"""
Example queue worker to trigger Memorization Agent pipelines.

Pattern:
- Poll a queue (placeholder fetch_task) for tasks containing path/tenant_id/etc.
- Build routing context and call the pipeline directly (same DAG as watch_and_run)
- Record success/failure, with simple retry/backoff.

Notes:
- Replace fetch_task/ack_task/nack_task with your queue client (Kafka/Redis/SQS, etc.).
- This script is intentionally minimal and synchronous for clarity; production should
  use proper consumer libraries and metrics.
"""

from __future__ import annotations

import asyncio
import os
from dataclasses import asdict
from typing import Any, Dict, Optional, Tuple

from modules.memorization_agent.application.config import (
    build_routing_context,
    load_memorization_config,
)
from modules.memorization_agent.application.memory_config import resolve_memory_api_url
from modules.memorization_agent.application.pipeline_runner import build_orchestrator, extract_sampling_log
from modules.memorization_agent.application.services.routing import build_routing_headers
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig


# ---- queue placeholders (replace with real implementation) ----
def fetch_task() -> Optional[Dict[str, Any]]:
    """Return a task dict or None if queue empty.

    Expected fields: path, tenant_id, run_id?, trace_id?, user_ids?, memory_domain?
    """
    return None  # replace with real fetch


def ack_task(task: Dict[str, Any]) -> None:
    """Acknowledge successful processing."""
    return


def nack_task(task: Dict[str, Any], *, retry: bool = True) -> None:
    """Negatively acknowledge (optionally retry)."""
    return


# ---- orchestrator setup ----
def _build_runtime() -> Tuple[Orchestrator, OrchestratorConfig, Dict[str, Any], Dict[str, Any], str | None]:
    cfg_path = os.getenv("MEMA_CONFIG")
    cfg = load_memorization_config(cfg_path)
    orch, orch_cfg = build_orchestrator(cfg)
    sampling_log = extract_sampling_log(cfg)
    memory_api_url = resolve_memory_api_url(cfg)
    return orch, orch_cfg, cfg, sampling_log, memory_api_url


async def process_task(
    task: Dict[str, Any],
    orch: Orchestrator,
    orch_cfg: OrchestratorConfig,
    cfg: Dict[str, Any],
    sampling_log: Dict[str, Any],
    memory_api_url: str | None,
) -> Dict[str, Any]:
    path = task.get("path")
    if not path or not os.path.exists(path):
        raise FileNotFoundError(f"input not found: {path}")
    rctx = build_routing_context(
        cfg,
        path,
        run_id=task.get("run_id"),
        trace_id=task.get("trace_id"),
        tenant_id=task.get("tenant_id"),
    ).as_dict()
    if task.get("user_ids") is not None:
        rctx["user_id"] = list(task["user_ids"])
    if task.get("memory_domain"):
        rctx["memory_domain"] = task["memory_domain"]
    # Recompute routing headers after task-level overrides to keep HTTP attribution correct.
    rctx["routing_headers"] = build_routing_headers(rctx)
    extra_ctx: Dict[str, Any] = {
        "sampling_log": sampling_log,
        "orchestrator_config": asdict(orch_cfg),
    }
    if memory_api_url:
        extra_ctx["memory_api_url"] = memory_api_url
    return await orch.process_video(path, routing_ctx=rctx, extra_ctx=extra_ctx)


async def main_loop() -> None:
    orch, orch_cfg, cfg, slog, memory_api_url = _build_runtime()
    backoff = 0.2
    while True:
        task = fetch_task()
        if not task:
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 5.0)
            continue
        backoff = 0.2
        try:
            res = await process_task(task, orch, orch_cfg, cfg, slog, memory_api_url)
            ack_task(task)
            # optional: log res["summary"]
        except Exception:
            nack_task(task, retry=True)
            # optional: add logging/metrics here


if __name__ == "__main__":
    asyncio.run(main_loop())
