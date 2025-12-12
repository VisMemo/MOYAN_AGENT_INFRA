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
import time
from typing import Any, Dict, Optional

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.application.config import (
    build_routing_context,
    load_memorization_config,
)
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
def _define_default_dag():
    return [
        ("probe", lambda ctx: steps.step_probe(ctx), []),
        ("slice", lambda ctx: steps.step_slice(ctx), ["probe"]),
        ("vision", lambda ctx: steps.step_vision(ctx), ["slice"]),
        ("audio", lambda ctx: steps.step_audio(ctx), ["slice"]),
        ("semantic_enhance", lambda ctx: steps.step_semantic_enhance(ctx), ["vision", "audio"]),
        ("fusion", lambda ctx: steps.step_fusion(ctx), ["vision", "audio"]),
        ("build_graph", lambda ctx: steps.step_build_graph(ctx), ["fusion", "semantic_enhance"]),
        ("write_memory", lambda ctx: steps.step_write_memory(ctx), ["build_graph"]),
        ("report", lambda ctx: steps.step_report(ctx), ["write_memory"]),
    ]


def _build_orchestrator() -> tuple[Orchestrator, Dict[str, Any], Dict[str, Any]]:
    cfg_path = os.getenv("MEMA_CONFIG")
    cfg = load_memorization_config(cfg_path)
    pipe_cfg = (cfg.get("pipeline") or {}) if isinstance(cfg.get("pipeline"), dict) else {}
    orch_cfg = OrchestratorConfig(
        concurrency=int(pipe_cfg.get("concurrency", 1)),
        max_retries=int(pipe_cfg.get("max_retries", 2)),
        backoff_base_ms=int(pipe_cfg.get("backoff_base_ms", 200)),
        backoff_max_ms=int(pipe_cfg.get("backoff_max_ms", 1500)),
        cache_dir=str(pipe_cfg.get("cache_dir", ".cache/memorization")),
        artifacts_dir=str(pipe_cfg.get("artifacts_dir", ".artifacts/memorization")),
        summary_enabled=True,
        summary_sample=float(pipe_cfg.get("summary_sample", 1.0)),
    )
    orch = Orchestrator(orch_cfg)
    orch.define_dag(_define_default_dag())
    sampling_log = (pipe_cfg.get("sampling_log") or {}) if isinstance(pipe_cfg.get("sampling_log"), dict) else {}
    return orch, cfg, sampling_log


async def process_task(task: Dict[str, Any], orch: Orchestrator, cfg: Dict[str, Any], sampling_log: Dict[str, Any]) -> Dict[str, Any]:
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
    return await orch.process_video(path, routing_ctx=rctx, extra_ctx={"sampling_log": sampling_log})


async def main_loop() -> None:
    orch, cfg, slog = _build_orchestrator()
    backoff = 0.2
    while True:
        task = fetch_task()
        if not task:
            await asyncio.sleep(backoff)
            backoff = min(backoff * 2, 5.0)
            continue
        backoff = 0.2
        try:
            res = await process_task(task, orch, cfg, slog)
            ack_task(task)
            # optional: log res["summary"]
        except Exception:
            nack_task(task, retry=True)
            # optional: add logging/metrics here


if __name__ == "__main__":
    asyncio.run(main_loop())
