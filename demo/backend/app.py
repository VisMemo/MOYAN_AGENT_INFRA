from __future__ import annotations

"""
FastAPI 最薄后端：
- POST /api/video_jobs           创建并启动处理任务（URL 或 文件）
- GET  /api/video_jobs/{id}/status  查询进度
- GET  /api/video_jobs/{id}/events  订阅进度事件（SSE）
- GET  /api/video_jobs/{id}/graph   获取知识图谱快照
- POST /api/chat                   （可选）与记忆Agent对话

约束：
- 不改动原算法；仅封装 Notebook 02/04 的代码和 pipeline_steps。
"""

import asyncio
import os
import uuid
from typing import Dict, Any, Optional

from fastapi import FastAPI, UploadFile, File, HTTPException
from fastapi.responses import StreamingResponse, JSONResponse, FileResponse, PlainTextResponse
import os as _os
from pydantic import BaseModel

from .services.job_store import JobStore, JobStatus
from .services.event_bus import EventBus
from .services.orchestrator import Orchestrator, OrchestratorConfig
from .types.job import JobCreateResp, JobStatusResp
from .types.graph import GraphSnapshot
from .services.agent_bridge import AgentBridge


app = FastAPI(title="MOYAN Demo Backend")

job_store = JobStore()
events = EventBus()
orchestrator = Orchestrator(job_store=job_store, events=events)
agent = AgentBridge()


class JobCreateBody(BaseModel):
    video_url: Optional[str] = None
    user_id: Optional[str] = None
    domain: Optional[str] = None


@app.post("/api/video_jobs", response_model=JobCreateResp)
async def create_job_json(body: JobCreateBody):
    if not body or not body.video_url:
        raise HTTPException(status_code=400, detail="video_url required")

    job_id = str(uuid.uuid4())
    job_store.create(job_id, user_id=body.user_id or "demo_user", domain=body.domain or job_id)

    async def _runner():
        cfg = OrchestratorConfig(
            video_path=body.video_url,
            user_id=job_store.get(job_id).user_id or "demo_user",
            domain=job_store.get(job_id).domain or "demo_domain",
        )
        await orchestrator.run(job_id, cfg)

    asyncio.create_task(_runner())
    return JobCreateResp(job_id=job_id)


@app.post("/api/video_jobs/upload", response_model=JobCreateResp)
async def create_job_upload(file: UploadFile = File(...)):
    job_id = str(uuid.uuid4())
    job_store.create(job_id, user_id="demo_user", domain=job_id)

    # 将上传的文件保存到临时目录
    os.makedirs(".artifacts/demo_uploads", exist_ok=True)
    local_path = os.path.join(".artifacts/demo_uploads", f"{job_id}_{file.filename}")
    content = await file.read()
    with open(local_path, "wb") as f:
        f.write(content)

    # 生成首帧缩略图（最佳努力，不影响主流程）
    try:
        os.makedirs(".artifacts/thumbnails", exist_ok=True)
        thumb_path = os.path.join(".artifacts/thumbnails", f"{job_id}.jpg")
        try:
            try:
                from moviepy.editor import VideoFileClip  # type: ignore
            except ImportError:  # pragma: no cover
                from moviepy import VideoFileClip  # type: ignore

            with VideoFileClip(local_path) as clip:
                frame = clip.get_frame(0)
                from PIL import Image  # type: ignore

                im = Image.fromarray(frame)
                im.save(thumb_path, format="JPEG", quality=80)
        except Exception:
            # 退化：不生成缩略图
            pass
    except Exception:
        pass

    async def _runner():
        cfg = OrchestratorConfig(
            video_path=local_path,
            user_id=job_store.get(job_id).user_id or "demo_user",
            domain=job_store.get(job_id).domain or "demo_domain",
        )
        await orchestrator.run(job_id, cfg)

    asyncio.create_task(_runner())
    return JobCreateResp(job_id=job_id)


@app.get("/api/video_jobs/{job_id}/status", response_model=JobStatusResp)
async def get_status(job_id: str):
    job = job_store.get(job_id)
    if not job:
        raise HTTPException(status_code=404, detail="job not found")
    return JobStatusResp(
        job_id=job_id,
        status=job.status.value,
        progress=job.progress,
        current_step=job.current_step,
        metrics=job.metrics,
        error=job.error,
    )


@app.get("/api/video_jobs/{job_id}/events")
async def sse(job_id: str):
    if not job_store.exists(job_id):
        raise HTTPException(status_code=404, detail="job not found")

    async def event_stream():
        import json
        import base64
        from fastapi.encoders import jsonable_encoder

        custom_encoder = {
            bytes: lambda b: base64.b64encode(b).decode("utf-8"),
            bytearray: lambda b: base64.b64encode(b).decode("utf-8"),
        }

        async for ev in events.subscribe(job_id):
            event_type = ev.get("event", "message")
            payload = {k: v for k, v in ev.items() if k != "event"}
            data = jsonable_encoder(payload, custom_encoder=custom_encoder)
            yield f"event: {event_type}\n" f"data: {json.dumps(data, ensure_ascii=False)}\n\n"

    headers = {"Cache-Control": "no-cache", "Content-Type": "text/event-stream"}
    return StreamingResponse(event_stream(), headers=headers)


@app.get("/api/video_jobs/{job_id}/graph", response_model=GraphSnapshot)
async def get_graph(job_id: str):
    snapshot = await orchestrator.get_graph_snapshot(job_id)
    if not snapshot:
        raise HTTPException(status_code=404, detail="graph not ready")
    return snapshot


@app.get("/api/video_jobs/{job_id}/thumbnail")
async def get_thumbnail(job_id: str):
    path = os.path.join(".artifacts/thumbnails", f"{job_id}.jpg")
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="thumbnail not found")
    return FileResponse(path, media_type="image/jpeg")


@app.get("/api/video_jobs/{job_id}/graph_image")
async def get_graph_image(job_id: str):
    ctx = orchestrator._ctx_map.get(job_id)
    if not ctx:
        raise HTTPException(status_code=404, detail="job not found")
    viz = ctx.ctx.get("visualization", {})
    image_path = viz.get("image_path")
    if not image_path or not os.path.exists(image_path):
        raise HTTPException(status_code=404, detail="graph image not ready")
    return FileResponse(image_path, media_type="image/png")


@app.get("/api/video_jobs/{job_id}/face_thumb/{index}")
async def get_face_thumb(job_id: str, index: int):
    ctx = orchestrator._ctx_map.get(job_id)
    if not ctx:
        raise HTTPException(status_code=404, detail="job not found")
    viz = ctx.ctx.get("visualization", {})
    thumbs = viz.get("face_thumbs") or []
    if index < 0 or index >= len(thumbs):
        raise HTTPException(status_code=404, detail="thumb not found")
    path = thumbs[index]
    if not os.path.exists(path):
        raise HTTPException(status_code=404, detail="thumb not found")
    return FileResponse(path, media_type="image/jpeg")


class ChatBody(BaseModel):
    job_id: Optional[str] = None
    message: str


@app.post("/api/chat")
async def chat(body: ChatBody):
    # 预留：对接 Experiment/04 的 OpenEndedAgent
    if not body.message:
        raise HTTPException(status_code=400, detail="message required")
    scope: Dict[str, Any] | None = None
    if body.job_id:
        job = job_store.get(body.job_id)
        if job:
            scope = {
                "run_id": body.job_id,
                "memory_domain": job.domain or "demo_domain",
                "user_id": job.user_id or "demo_user",
            }
    res = await agent.chat(job_id=body.job_id, message=body.message, scope=scope)
    return {"answer": res.answer, "trace": res.trace}

@app.post("/api/chat/stream")
async def chat_stream(body: ChatBody):
    """流式Agent对话接口 - 快速响应版本"""
    if not body.message:
        raise HTTPException(status_code=400, detail="message required")

    scope: Dict[str, Any] | None = None
    if body.job_id:
        job = job_store.get(body.job_id)
        if job:
            scope = {
                "run_id": body.job_id,
                "memory_domain": job.domain or "demo_domain",
                "user_id": job.user_id or "demo_user",
            }

    async def event_stream():
        import json
        from fastapi.encoders import jsonable_encoder

        try:
            # 获取流式响应生成器
            async for chunk in agent.chat_stream(
                job_id=body.job_id,
                message=body.message,
                scope=scope
            ):
                # 简化事件类型，只关注核心内容
                if chunk.get("type") in ["start", "content", "end", "error"]:
                    yield f"event: {chunk['type']}\n"
                    yield f"data: {json.dumps(jsonable_encoder(chunk), ensure_ascii=False)}\n\n"

        except Exception as e:
            error_chunk = {
                "type": "error",
                "content": f"❌ 处理失败: {str(e)}"
            }
            yield f"event: error\n"
            yield f"data: {json.dumps(jsonable_encoder(error_chunk), ensure_ascii=False)}\n\n"

    headers = {
        "Cache-Control": "no-cache",
        "Content-Type": "text/event-stream",
        "Connection": "keep-alive",
        "Access-Control-Allow-Origin": "*",
        "Access-Control-Allow-Headers": "*"
    }
    return StreamingResponse(event_stream(), headers=headers)
@app.get("/")
async def serve_index():
    # 同源提供前端页面，避免 CORS/Origin 问题
    base = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", "frontend"))
    path = _os.path.join(base, "index.html")
    if not _os.path.exists(path):
        raise HTTPException(status_code=404, detail="frontend index not found")
    return FileResponse(path)


@app.get("/favicon.ico")
async def favicon():
    return PlainTextResponse("", status_code=204)
