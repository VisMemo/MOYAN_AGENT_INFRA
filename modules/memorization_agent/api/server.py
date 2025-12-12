from __future__ import annotations

"""
Memorization Agent ops server（内网用途）：
- 可观测性：/health, /metrics_prom
- 轻量内网配置：/config/co_occurs
- 内网触发入口：/ingest 提交任务，/ingest/{task_id} 查询状态

说明：
- ingestor 复用默认管线 DAG（与 scripts/watch_and_run.py 同步），适合内网 webhook/测试触发。
- 不面向公网；长任务在后台执行，状态存内存（进程内），用于短期观测与回放。
"""

import asyncio
import os
import uuid
from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, HTTPException
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.application.config import (
    build_routing_context,
    load_memorization_config,
)
from modules.memorization_agent.application.metrics import metrics_text
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application.runtime_config import as_dict as runtime_as_dict
from modules.memorization_agent.application import runtime_config as rtconf
from modules.memorization_agent.application.services.routing import build_routing_headers


app = FastAPI(title="Memorization Agent Ops")


# --- runtime orchestrator/cache ---
_RUNTIME: Dict[str, Any] = {"orch": None, "cfg": None, "sampling_log": {}}
_TASKS: Dict[str, Dict[str, Any]] = {}
_TASK_LOCK = asyncio.Lock()


def _define_default_dag():
    """Keep in sync with scripts/watch_and_run.py."""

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


def _ensure_runtime() -> Tuple[Orchestrator, Dict[str, Any], Dict[str, Any]]:
    if _RUNTIME["orch"] is not None:
        return _RUNTIME["orch"], _RUNTIME["cfg"], _RUNTIME["sampling_log"]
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
    _RUNTIME.update({"orch": orch, "cfg": cfg, "sampling_log": sampling_log})
    return orch, cfg, sampling_log


async def _run_pipeline(video_path: str, routing_ctx: Dict[str, Any]) -> Dict[str, Any]:
    orch, cfg, sampling_log = _ensure_runtime()
    return await orch.process_video(video_path, routing_ctx=routing_ctx, extra_ctx={"sampling_log": sampling_log})


def _routing_with_overrides(
    cfg: Dict[str, Any],
    video_path: str,
    tenant_id: Optional[str],
    run_id: Optional[str],
    trace_id: Optional[str],
    user_ids: Optional[List[str]],
    memory_domain: Optional[str],
) -> Dict[str, Any]:
    rctx = build_routing_context(cfg, video_path, run_id=run_id, trace_id=trace_id, tenant_id=tenant_id)
    data = rctx.as_dict()
    if user_ids is not None:
        data["user_id"] = list(user_ids)
    if memory_domain:
        data["memory_domain"] = memory_domain
    # rebuild routing headers if overrides were applied
    data["routing_headers"] = build_routing_headers(
        {"tenant_id": data.get("tenant_id"), "run_id": data.get("run_id"), "user_id": data.get("user_id")}
    )
    return data


# --- API models ---
class IngestRequest(BaseModel):
    path: str
    tenant_id: Optional[str] = None
    run_id: Optional[str] = None
    trace_id: Optional[str] = None
    user_ids: Optional[List[str]] = None
    memory_domain: Optional[str] = None


class IngestResponse(BaseModel):
    task_id: str
    status: str


@app.get("/health")
async def health() -> Dict[str, Any]:
    return {"status": "ok", "agent": "memorization", "version": "v0"}


@app.get("/metrics_prom")
async def metrics_prom():
    return PlainTextResponse(metrics_text())


@app.get("/config/co_occurs")
async def get_co_occurs() -> Dict[str, Any]:
    return runtime_as_dict()


@app.post("/config/co_occurs")
async def set_co_occurs(body: Dict[str, Any]):
    co = (body.get("co_occurs") or {}) if isinstance(body, dict) else {}
    try:
        rtconf.set_cooccurs_override(
            time_window_s=co.get("time_window_s"),
            entity_overlap_only=co.get("entity_overlap_only"),
            max_pairs_per_clip=co.get("max_pairs_per_clip"),
        )
        return runtime_as_dict()
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


@app.post("/ingest", response_model=IngestResponse)
async def ingest(req: IngestRequest):
    # Basic file presence check to fail fast
    if not os.path.exists(req.path):
        raise HTTPException(status_code=400, detail="path_not_found")

    # Initialize runtime (orch + cfg) early to surface config errors upfront
    _, cfg, _ = _ensure_runtime()

    task_id = req.run_id or f"task-{uuid.uuid4().hex}"
    routing_ctx = _routing_with_overrides(
        cfg=cfg,
        video_path=req.path,
        tenant_id=req.tenant_id,
        run_id=task_id,  # keep run_id == task_id for traceability if not provided
        trace_id=req.trace_id,
        user_ids=req.user_ids,
        memory_domain=req.memory_domain,
    )

    async with _TASK_LOCK:
        _TASKS[task_id] = {"status": "queued", "path": req.path, "routing_ctx": routing_ctx}

    async def _worker():
        async with _TASK_LOCK:
            if task_id in _TASKS:
                _TASKS[task_id]["status"] = "running"
        try:
            res = await _run_pipeline(req.path, routing_ctx)
            async with _TASK_LOCK:
                if task_id in _TASKS:
                    _TASKS[task_id].update({"status": "succeeded", "result": res})
        except Exception as exc:  # pragma: no cover - runtime safety net
            async with _TASK_LOCK:
                if task_id in _TASKS:
                    _TASKS[task_id].update({"status": "failed", "error": str(exc)})

    asyncio.create_task(_worker())
    return IngestResponse(task_id=task_id, status="queued")


@app.get("/ingest/{task_id}")
async def ingest_status(task_id: str):
    async with _TASK_LOCK:
        data = _TASKS.get(task_id)
    if not data:
        raise HTTPException(status_code=404, detail="task_not_found")
    return data


def main():
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8081)


if __name__ == "__main__":
    main()
