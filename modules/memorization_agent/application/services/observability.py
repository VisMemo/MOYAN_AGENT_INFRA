from __future__ import annotations

"""
Structured logging and artifact helpers for the graph-builder pipeline.

Responsibilities
- Emit stage-scoped logs with stable event names: memorization.graph_builder.<stage>.
- Record Prometheus-compatible counters/histograms via the lightweight metrics registry.
- Persist per-run artifacts to a stable directory for later replay.
"""

import json
import logging
import os
import time
from contextlib import contextmanager
from typing import Any, Dict, Mapping, MutableMapping

from modules.memorization_agent.application.metrics import inc, observe
from modules.shared.infra.blob_store import ensure_dir


_logger = logging.getLogger("memorization.graph_builder")


def _run_artifact_dir(ctx: Mapping[str, Any] | None, *, default_root: str = ".artifacts/memorization") -> str:
    rctx = ctx.get("routing_ctx") if isinstance(ctx, Mapping) else {}  # type: ignore[attr-defined]
    run_id = None
    if isinstance(rctx, Mapping):
        run_id = rctx.get("run_id") or rctx.get("trace_id")
    if not run_id:
        run_id = f"run-{int(time.time() * 1000)}"

    orch_cfg = ctx.get("orchestrator_config") if isinstance(ctx, Mapping) else {}  # type: ignore[attr-defined]
    root_dir = default_root
    if isinstance(orch_cfg, Mapping) and orch_cfg.get("artifacts_dir"):
        root_dir = str(orch_cfg["artifacts_dir"])

    path = os.path.join(root_dir, "graph_builder", str(run_id))
    ensure_dir(path)
    return path


def persist_stage_artifact(ctx: MutableMapping[str, Any], name: str, payload: Any) -> str:
    """Persist a JSON artifact under the run-scoped directory and return its path."""

    run_dir = _run_artifact_dir(ctx)
    path = os.path.join(run_dir, f"{name}.json")
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)
    ctx.setdefault("_artifacts", {})[name] = path
    return path


def health_summary() -> Dict[str, Any]:
    """Lightweight health stub for embedders/assets readiness."""
    components: Dict[str, Any] = {"graph_builder": "ok"}
    try:
        # check artifacts/cache dirs writable
        ensure_dir(".artifacts/memorization")
        ensure_dir(".cache/memorization")
    except Exception as e:
        components["graph_builder"] = f"degraded:{type(e).__name__}"
    return {"status": "ok" if components.get("graph_builder") == "ok" else "degraded", "components": components}


def log_stage(stage: str, *, status: str, latency_ms: int, counts: Mapping[str, Any] | None = None) -> None:
    counts = counts or {}
    payload = {
        "event": f"memorization.graph_builder.{stage}",
        "stage": stage,
        "status": status,
        "latency_ms": latency_ms,
        **{f"count_{k}": v for k, v in counts.items()},
    }
    try:
        _logger.info(payload["event"], extra=payload)
    except (AttributeError, TypeError, ValueError) as e:
        # Logging must never break the pipeline, but we should note failures
        import sys
        print(
            f"WARNING: Failed to log stage event: {payload.get('event', 'unknown')} - {type(e).__name__}: {e}",
            file=sys.stderr,
        )
    except Exception as e:
        # Catch-all for unexpected logging failures (e.g., handler misconfiguration)
        import sys
        print(
            f"ERROR: Unexpected logging failure for event {payload.get('event', 'unknown')}: {type(e).__name__}: {e}",
            file=sys.stderr,
        )

    inc(
        "memorization_graph_builder_stage_total",
        labels={"stage": stage, "status": status},
    )
    observe(
        "memorization_graph_builder_stage_latency_ms",
        latency_ms,
        labels={"stage": stage},
    )
    for key, val in counts.items():
        observe(
            "memorization_graph_builder_stage_counts",
            float(val) if isinstance(val, (int, float)) else 0.0,
            labels={"stage": stage, "metric": str(key)},
        )


@contextmanager
def stage_span(stage: str, *, ctx: MutableMapping[str, Any] | None = None):
    """Context manager to emit stage metrics/logs.

    Usage:
    >>> with stage_span("build_graph") as record:
    ...     record(nodes=3, edges=2)
    """

    t0 = time.perf_counter()
    counts: dict[str, Any] = {}

    def record(**kwargs: Any) -> None:
        counts.update(kwargs)

    status = "ok"
    try:
        yield record
    except Exception:
        status = "error"
        raise
    finally:
        latency_ms = int((time.perf_counter() - t0) * 1000)
        log_stage(stage, status=status, latency_ms=latency_ms, counts=counts)
        if ctx is not None:
            ctx.setdefault("_stage_stats", {})[stage] = {"latency_ms": latency_ms, "status": status, **counts}


__all__ = ["stage_span", "persist_stage_artifact", "log_stage"]
