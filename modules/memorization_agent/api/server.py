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
import re
import time
import subprocess
import uuid
from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel

from modules.memorization_agent.application.config import (
    build_routing_context,
    load_memorization_config,
)
from modules.memorization_agent.application.memory_config import resolve_memory_api_url
from modules.memorization_agent.application.metrics import metrics_text
from modules.memorization_agent.application.orchestrator import Orchestrator
from modules.memorization_agent.application.pipeline_runner import (
    build_orchestrator,
    default_dag,
    extract_sampling_log,
)
from modules.memorization_agent.application.runtime_config import as_dict as runtime_as_dict
from modules.memorization_agent.application import runtime_config as rtconf
from modules.memorization_agent.application.services.routing import build_routing_headers


app = FastAPI(title="Memorization Agent Ops")

# Best-effort load `.env` used by memory module so LLM/embedding keys are available
# even when starting ops server directly.
try:  # pragma: no cover - optional dependency
    from dotenv import load_dotenv  # type: ignore

    _MEM_ENV = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..", "memory", "config", ".env"))
    if os.path.exists(_MEM_ENV):
        load_dotenv(_MEM_ENV, override=True)
except Exception:
    pass


# --- runtime orchestrator/cache ---
_RUNTIME: Dict[str, Any] = {"orch": None, "cfg": None, "sampling_log": {}, "orch_cfg": None, "memory_api_url": None}
_TASKS: Dict[str, Dict[str, Any]] = {}
_TASK_LOCK = asyncio.Lock()

_SAFE_EVIDENCE_ID = re.compile(r"^[a-zA-Z0-9_-]{1,128}$")
_SAFE_SEGMENT_ID = re.compile(r"^[a-zA-Z0-9_.:#-]{1,160}$")


def _ensure_runtime() -> Tuple[Orchestrator, Dict[str, Any], Dict[str, Any], Any, str | None]:
    if _RUNTIME["orch"] is not None:
        return (
            _RUNTIME["orch"],
            _RUNTIME["cfg"],
            _RUNTIME["sampling_log"],
            _RUNTIME["orch_cfg"],
            _RUNTIME["memory_api_url"],
        )
    cfg_path = os.getenv("MEMA_CONFIG")
    cfg = load_memorization_config(cfg_path)
    orch, orch_cfg = build_orchestrator(cfg)
    sampling_log = extract_sampling_log(cfg)
    memory_api_url = resolve_memory_api_url(cfg)
    _RUNTIME.update(
        {"orch": orch, "cfg": cfg, "sampling_log": sampling_log, "orch_cfg": orch_cfg, "memory_api_url": memory_api_url}
    )
    return orch, cfg, sampling_log, orch_cfg, memory_api_url


def _demo_strict_enabled() -> bool:
    val = os.getenv("MEMA_DEMO_STRICT", "")
    if not val:
        return False
    return str(val).strip().lower() in {"1", "true", "yes", "on"}


def _require_demo_semantics(routing_ctx: Dict[str, Any]) -> None:
    if not bool(routing_ctx.get("enable_llm_semantic", False)):
        raise HTTPException(status_code=400, detail="llm_semantic_required")
    if not bool(routing_ctx.get("enable_diarization", False)):
        raise HTTPException(status_code=400, detail="diarization_required")

    provider = ""
    model = ""
    try:
        from modules.memory.application.config import load_memory_config, get_llm_selection

        mem_cfg = load_memory_config()
        sel = get_llm_selection(mem_cfg, "multimodal")
        provider = str(sel.get("provider") or "").lower()
        model = str(sel.get("model") or "")
    except Exception:
        provider = ""
        model = ""

    if provider == "openrouter" and not os.getenv("OPENROUTER_API_KEY"):
        raise HTTPException(status_code=400, detail="openrouter_api_key_missing")

    try:
        from modules.memory.application.llm_adapter import build_llm_from_config

        adapter = build_llm_from_config("multimodal")
    except Exception:
        adapter = None
    if adapter is None:
        suffix = f":{provider}:{model}" if provider or model else ""
        raise HTTPException(status_code=400, detail=f"multimodal_llm_not_ready{suffix}")


async def _run_pipeline(video_path: str, routing_ctx: Dict[str, Any]) -> Dict[str, Any]:
    orch, _, sampling_log, orch_cfg, memory_api_url = _ensure_runtime()
    extra_ctx: Dict[str, Any] = {
        "sampling_log": sampling_log,
        "orchestrator_config": asdict(orch_cfg),
        "graph_write_required": True,
    }
    if memory_api_url:
        extra_ctx["memory_api_url"] = memory_api_url
        tenant_id = None
        if isinstance(routing_ctx, dict):
            tenant_id = routing_ctx.get("tenant_id")
        if tenant_id:
            from modules.memorization_agent.api.graph_client import GraphApiClient

            extra_ctx["memory_client"] = GraphApiClient(memory_api_url, str(tenant_id))
    return await orch.process_video(video_path, routing_ctx=routing_ctx, extra_ctx=extra_ctx)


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


class IngestStatusResponse(BaseModel):
    task_id: str
    status: str
    path: str
    queued_at: Optional[float] = None
    started_at: Optional[float] = None
    finished_at: Optional[float] = None
    error: Optional[str] = None
    progress: Dict[str, Any] = {}


def _minimal_routing_ctx(routing_ctx: Any) -> Dict[str, Any]:
    if not isinstance(routing_ctx, dict):
        return {}
    return {
        "tenant_id": routing_ctx.get("tenant_id"),
        "run_id": routing_ctx.get("run_id"),
        "user_id": routing_ctx.get("user_id"),
        "memory_domain": routing_ctx.get("memory_domain"),
        "trace_id": routing_ctx.get("trace_id"),
    }


def _extract_progress_from_result(res: Any) -> Dict[str, Any]:
    if not isinstance(res, dict):
        return {}
    out: Dict[str, Any] = {}

    summary = res.get("summary") if isinstance(res.get("summary"), dict) else {}
    if summary:
        steps = []
        for k, v in summary.items():
            if not (isinstance(k, str) and k.startswith("step_") and isinstance(v, dict)):
                continue
            steps.append(
                {
                    "name": k.removeprefix("step_"),
                    "status": v.get("status"),
                    "attempt": v.get("attempt"),
                    "attempts": v.get("attempts"),
                    "latency_ms": v.get("latency_ms"),
                }
            )
        steps.sort(key=lambda x: str(x.get("name") or ""))
        out["steps"] = steps
        out["run_latency_ms"] = summary.get("run_latency_ms")
        out["trace_id"] = summary.get("trace_id")

    results = res.get("results") if isinstance(res.get("results"), dict) else {}
    if results:
        build_graph = results.get("build_graph") if isinstance(results.get("build_graph"), dict) else {}
        fusion = results.get("fusion") if isinstance(results.get("fusion"), dict) else {}
        write_memory = results.get("write_memory")

        if build_graph:
            out["build_graph"] = {
                "vg_nodes": build_graph.get("vg_nodes"),
                "vg_edges": build_graph.get("vg_edges"),
                "node_types": build_graph.get("node_types"),
                "edge_types": build_graph.get("edge_types"),
            }
        if fusion:
            out["fusion"] = {
                "face_links": fusion.get("face_links"),
                "voice_links": fusion.get("voice_links"),
                "semantic_links": fusion.get("semantic_links"),
                "episodes": len(fusion.get("episodic_nodes") or []) if isinstance(fusion.get("episodic_nodes"), list) else None,
            }
        if isinstance(write_memory, (list, tuple)) and len(write_memory) == 2 and isinstance(write_memory[1], dict):
            out["write_memory"] = {
                "written": write_memory[1].get("written"),
                "mapped_entries": write_memory[1].get("mapped_entries"),
                "mapped_edges": write_memory[1].get("mapped_edges"),
            }

    return out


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
    tenant_id = str(req.tenant_id or "").strip()
    if not tenant_id:
        raise HTTPException(status_code=400, detail="missing_tenant_id")

    # Basic file presence check to fail fast
    if not os.path.exists(req.path):
        raise HTTPException(status_code=400, detail="path_not_found")

    # Initialize runtime (orch + cfg) early to surface config errors upfront
    _, cfg, _, _, memory_api_url = _ensure_runtime()
    if not memory_api_url:
        raise HTTPException(status_code=400, detail="MEMA_MEMORY_API_URL_required")

    run_id = str(req.run_id or "").strip()
    task_id = run_id or f"task-{uuid.uuid4().hex}"
    routing_ctx = _routing_with_overrides(
        cfg=cfg,
        video_path=req.path,
        tenant_id=tenant_id,
        run_id=task_id,  # keep run_id == task_id for traceability if not provided
        trace_id=req.trace_id,
        user_ids=req.user_ids,
        memory_domain=req.memory_domain,
    )
    if _demo_strict_enabled():
        _require_demo_semantics(routing_ctx)

    async with _TASK_LOCK:
        _TASKS[task_id] = {
            "status": "queued",
            "path": req.path,
            "routing_ctx": routing_ctx,
            "queued_at": time.time(),
            "started_at": None,
            "finished_at": None,
        }

    async def _worker():
        async with _TASK_LOCK:
            if task_id in _TASKS:
                _TASKS[task_id]["status"] = "running"
                _TASKS[task_id]["started_at"] = time.time()
        try:
            res = await _run_pipeline(req.path, routing_ctx)
            async with _TASK_LOCK:
                if task_id in _TASKS:
                    _TASKS[task_id].update({"status": "succeeded", "result": res, "finished_at": time.time()})
        except Exception as exc:  # pragma: no cover - runtime safety net
            async with _TASK_LOCK:
                if task_id in _TASKS:
                    _TASKS[task_id].update({"status": "failed", "error": str(exc), "finished_at": time.time()})

    asyncio.create_task(_worker())
    return IngestResponse(task_id=task_id, status="queued")


@app.get("/ingest/{task_id}")
async def ingest_status(task_id: str):
    async with _TASK_LOCK:
        data = _TASKS.get(task_id)
    if not data:
        raise HTTPException(status_code=404, detail="task_not_found")
    return data


@app.get("/ingest/{task_id}/status", response_model=IngestStatusResponse)
async def ingest_status_slim(task_id: str):
    async with _TASK_LOCK:
        data = _TASKS.get(task_id)
    if not data:
        raise HTTPException(status_code=404, detail="task_not_found")

    routing_ctx = _minimal_routing_ctx(data.get("routing_ctx"))
    progress = {
        "routing_ctx": routing_ctx,
        "steps_total": len(default_dag()),
    }

    if data.get("status") in ("succeeded", "failed"):
        progress.update(_extract_progress_from_result(data.get("result")))

    return IngestStatusResponse(
        task_id=task_id,
        status=str(data.get("status") or ""),
        path=str(data.get("path") or ""),
        queued_at=data.get("queued_at"),
        started_at=data.get("started_at"),
        finished_at=data.get("finished_at"),
        error=data.get("error"),
        progress=progress,
    )


@app.get("/media/faces/{evidence_id}.jpg")
async def get_face_image(evidence_id: str):
    """Serve face evidence images stored under artifacts_dir/evidence_media/faces.

    Demo-only convenience endpoint. Do not expose this publicly without auth + storage isolation.
    """
    ev_id = (evidence_id or "").strip()
    if not _SAFE_EVIDENCE_ID.match(ev_id):
        raise HTTPException(status_code=400, detail="invalid_evidence_id")

    orch, _, _, _, _ = _ensure_runtime()
    base = (Path(orch.cfg.artifacts_dir).resolve() / "evidence_media" / "faces").resolve()
    path = (base / f"{ev_id}.jpg").resolve()
    if not str(path).startswith(str(base)):
        raise HTTPException(status_code=400, detail="invalid_path")
    if not path.exists():
        raise HTTPException(status_code=404, detail="not_found")
    return FileResponse(
        str(path),
        media_type="image/jpeg",
        filename=path.name,
        headers={"Cache-Control": "public, max-age=3600"},
    )


@app.get("/media/voices/{evidence_id}.wav")
async def get_voice_audio(evidence_id: str):
    """Serve voice evidence audio stored under artifacts_dir/evidence_media/voices."""
    ev_id = (evidence_id or "").strip()
    if not _SAFE_EVIDENCE_ID.match(ev_id):
        raise HTTPException(status_code=400, detail="invalid_evidence_id")

    orch, _, _, _, _ = _ensure_runtime()
    base = (Path(orch.cfg.artifacts_dir).resolve() / "evidence_media" / "voices").resolve()
    path = (base / f"{ev_id}.wav").resolve()
    if not str(path).startswith(str(base)):
        raise HTTPException(status_code=400, detail="invalid_path")
    if not path.exists():
        raise HTTPException(status_code=404, detail="not_found")
    return FileResponse(
        str(path),
        media_type="audio/wav",
        filename=path.name,
        headers={"Cache-Control": "public, max-age=3600"},
    )


@app.get("/media/segments/{segment_id}.mp4")
async def get_segment_clip(segment_id: str, start: float, end: float):
    """Serve a video clip for a segment id, cached under artifacts_dir/segment_media."""
    seg_id = (segment_id or "").strip()
    if not seg_id or "/" in seg_id or not _SAFE_SEGMENT_ID.match(seg_id):
        raise HTTPException(status_code=400, detail="invalid_segment_id")
    if start < 0 or end <= start:
        raise HTTPException(status_code=400, detail="invalid_time_range")
    if (end - start) > 120.0:
        raise HTTPException(status_code=400, detail="clip_too_long")

    run_id = seg_id.split("#", 1)[0] if "#" in seg_id else seg_id
    async with _TASK_LOCK:
        task = _TASKS.get(run_id)
    if not task:
        raise HTTPException(status_code=404, detail="task_not_found")
    video_path = str(task.get("path") or "")
    if not video_path or not os.path.exists(video_path):
        raise HTTPException(status_code=404, detail="video_not_found")

    orch, _, _, _, _ = _ensure_runtime()
    base = (Path(orch.cfg.artifacts_dir).resolve() / "segment_media" / run_id).resolve()
    base.mkdir(parents=True, exist_ok=True)
    # Replace '#' with '_' in filename to avoid ffmpeg treating '#' as a special sequence
    safe_seg_id = seg_id.replace("#", "_")
    clip_name = f"{safe_seg_id}_{start:.3f}_{end:.3f}.mp4"
    out_path = (base / clip_name).resolve()
    if not str(out_path).startswith(str(base)):
        raise HTTPException(status_code=400, detail="invalid_path")
    if not out_path.exists():
        tmp_path = base / f".{clip_name}.tmp"
        cmd = _build_ffmpeg_clip_cmd(start, end, video_path, tmp_path)
        try:
            subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            if tmp_path.exists():
                tmp_path.replace(out_path)
        except Exception:
            if tmp_path.exists():
                try:
                    tmp_path.unlink()
                except Exception:
                    pass
            raise HTTPException(status_code=500, detail="clip_extract_failed")

    return FileResponse(
        str(out_path),
        media_type="video/mp4",
        filename=out_path.name,
        headers={"Cache-Control": "public, max-age=3600"},
    )


def _build_ffmpeg_clip_cmd(start: float, end: float, video_path: str, tmp_path: Path) -> list[str]:
    duration = end - start
    return [
        "ffmpeg",
        "-y",
        "-ss",
        f"{start:.3f}",
        "-t",
        f"{duration:.3f}",
        "-i",
        video_path,
        "-c:v",
        "libx264",
        "-c:a",
        "aac",
        "-movflags",
        "+faststart",
        "-f",
        "mp4",  # Explicitly specify output format (required for .tmp extension)
        str(tmp_path),
    ]


def main():
    import uvicorn

    uvicorn.run(app, host="0.0.0.0", port=8081)


if __name__ == "__main__":
    main()
