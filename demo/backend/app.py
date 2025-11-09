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
import json
import re
import hashlib
from typing import Dict, Any, Optional
from urllib.parse import urlparse

from fastapi import FastAPI, UploadFile, File, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import StreamingResponse, JSONResponse, FileResponse, PlainTextResponse
from fastapi.encoders import jsonable_encoder
import os as _os
from pydantic import BaseModel

from .services.job_store import JobStore, JobStatus
from .services.event_bus import EventBus
from .services.orchestrator import Orchestrator, OrchestratorConfig
from .schemas.job import JobCreateResp, JobStatusResp
from .schemas.graph import GraphSnapshot
from .services.agent_bridge import AgentBridge
from .services.performance_service import RealPerformanceEvaluator
from .services.semantic_timeline import create_semantic_timeline


app = FastAPI(title="MOYAN Demo Backend")

job_store = JobStore()
events = EventBus()
orchestrator = Orchestrator(job_store=job_store, events=events)
agent = AgentBridge()

# 初始化性能评估器
# 注意：性能测试独立于DEMO_AGENT_OFFLINE，始终使用可用的记忆服务
performance_evaluator = RealPerformanceEvaluator(
    memory_service=agent.memory_service  # 性能测试可以使用，即使在离线模式下
)


# ==================== 记忆域生成辅助函数 ====================

def generate_memory_domain(
    job_id: str,
    video_name: Optional[str] = None,
    video_url: Optional[str] = None,
    video_content: Optional[bytes] = None
) -> str:
    """
    生成可读的记忆域名称

    优先级：
    1. 视频文件名（如果提供且可读）
    2. 从 URL 提取文件名
    3. 视频内容哈希（如果提供）
    4. JobID（兜底）

    格式：{可读部分}_{job_id前缀}
    """
    # 1. 优先使用视频名称
    if video_name:
        base_name = os.path.splitext(video_name)[0]
        if len(base_name) > 2:  # 确保名称有意义
            # 清理特殊字符，保留字母、数字、下划线、连字符
            clean_name = re.sub(r'[^a-zA-Z0-9_-]', '_', base_name)
            # 限制长度避免过长
            clean_name = clean_name[:20].strip('_')
            if clean_name:
                return f"{clean_name}_{job_id[:8]}"

    # 2. 从 URL 提取
    if video_url:
        try:
            parsed = urlparse(video_url)
            path_name = os.path.basename(parsed.path)
            if path_name:
                base_name = os.path.splitext(path_name)[0]
                clean_name = re.sub(r'[^a-zA-Z0-9_-]', '_', base_name)[:20].strip('_')
                if clean_name:
                    return f"{clean_name}_{job_id[:8]}"
        except:
            pass

    # 3. 使用内容哈希（文件上传场景）
    if video_content:
        try:
            hash_obj = hashlib.md5(video_content)
            hash_short = hash_obj.hexdigest()[:8]
            return f"v_{hash_short}_{job_id[:8]}"
        except:
            pass

    # 4. 兜底方案
    return job_id


def _demo_memory_domain() -> str:
    env_tag = os.getenv("DEMO_ENV_TAG", "local").strip() or "local"
    override = os.getenv("DEMO_DOMAIN", "").strip()
    return override or f"demo::{env_tag}"


def _video_hash_from_bytes(b: bytes) -> str:
    try:
        h = hashlib.md5(b).hexdigest()[:8]
        return f"vh::{h}"
    except Exception:
        return f"vh::{uuid.uuid4().hex[:8]}"


def _provisional_hash_from_url(url: str) -> str:
    try:
        parsed = urlparse(url)
        base = os.path.basename(parsed.path) or parsed.netloc or "url"
        h = hashlib.md5(base.encode("utf-8")).hexdigest()[:8]
        return f"vh::{h}"
    except Exception:
        return f"vh::{uuid.uuid4().hex[:8]}"


class JobCreateBody(BaseModel):
    video_url: Optional[str] = None
    video_name: Optional[str] = None  # 可选：视频文件名（用于生成可读记忆域）
    user_id: Optional[str] = None
    domain: Optional[str] = None  # 保留向后兼容，但会优先使用自动生成


@app.get("/api/health")
async def health_check():
    """健康检查端点 - 验证服务可用性"""
    agent_status = agent.get_status()
    return {
        "status": "healthy",
        "service": "MOYAN Demo Backend",
        "agent": agent_status
    }


# ==================== Fast Memory Agent API ====================

class FastChatBody(BaseModel):
    message: str
    user_id: Optional[str] = None
    memory_domain: Optional[str] = None
    run_id: Optional[str] = None


@app.post("/api/fast-chat")
async def fast_chat(body: FastChatBody):
    """Fast Memory Agent聊天端点 - 基于最佳实践"""
    try:
        if not body.message:
            raise HTTPException(status_code=400, detail="消息不能为空")

        scope = {
            "user_id": [body.user_id] if body.user_id else None,
            "memory_domain": body.memory_domain,
            "run_id": body.run_id
        }

        result = await agent.chat(
            job_id=None,
            message=body.message,
            scope=scope
        )

        return {
            "success": True,
            "answer": result.answer,
            "trace": result.trace,
            "processing_time": result.processing_time,
            "memory_hits": result.memory_hits
        }

    except Exception as e:
        return {
            "success": False,
            "error": str(e),
            "answer": "抱歉，处理您的请求时出现了错误。"
        }


@app.post("/api/fast-chat/stream")
async def fast_chat_stream(body: FastChatBody):
    """Fast Memory Agent流式聊天端点 - 实时用户体验"""
    try:
        if not body.message:
            raise HTTPException(status_code=400, detail="消息不能为空")

        scope = {
            "user_id": [body.user_id] if body.user_id else None,
            "memory_domain": body.memory_domain,
            "run_id": body.run_id
        }

        async def generate():
            try:
                async for event in agent.chat_stream(
                    job_id=None,
                    message=body.message,
                    scope=scope
                ):
                    yield f"event: {event.get('type', 'message')}\n"
                    yield f"data: {json.dumps(jsonable_encoder(event), ensure_ascii=False)}\n\n"
            except Exception as e:
                error_event = {
                    "type": "error",
                    "content": f"流式处理错误: {str(e)}"
                }
                yield f"event: error\n"
                yield f"data: {json.dumps(jsonable_encoder(error_event), ensure_ascii=False)}\n\n"

        return StreamingResponse(
            generate(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
                "Access-Control-Allow-Origin": "*",
                "Access-Control-Allow-Headers": "*",
            }
        )

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.websocket("/ws/fast-chat")
async def websocket_fast_chat(websocket: WebSocket):
    """WebSocket Fast Memory Agent - 实时交互"""
    await websocket.accept()

    try:
        # 接收初始消息
        data = await websocket.receive_json()
        message = data.get("message", "")

        if not message:
            await websocket.send_json({
                "type": "error",
                "content": "消息不能为空",
                "timestamp": asyncio.get_event_loop().time()
            })
            return

        scope = {
            "user_id": [data.get("user_id")] if data.get("user_id") else None,
            "memory_domain": data.get("memory_domain"),
            "run_id": data.get("run_id")
        }

        # 启动流式处理
        await agent.chat_stream_websocket(
            websocket=websocket,
            message=message,
            scope=scope
        )

    except WebSocketDisconnect:
        print("客户端断开连接")
    except Exception as e:
        try:
            await websocket.send_json({
                "type": "error",
                "content": f"WebSocket错误: {str(e)}",
                "timestamp": asyncio.get_event_loop().time()
            })
        except:
            pass


@app.get("/api/fast-chat/status")
async def get_fast_agent_status():
    """获取Fast Memory Agent状态"""
    return agent.get_status()


@app.get("/api/semantic/timeline")
async def get_semantic_timeline(job_id: Optional[str] = None):
    """获取语义时序信息：基于实际图谱快照构建（支持内存/磁盘回退）。"""
    try:
        # 必须指定 job_id
        if not job_id:
            return JSONResponse(status_code=400, content={"error": "未指定job_id"})

        # 作业存在性校验
        if not job_store.get(job_id):
            return JSONResponse(status_code=404, content={"error": "job不存在"})

        # 从 orchestrator 获取图谱快照（含磁盘快照回退）
        snapshot = await orchestrator.get_graph_snapshot(job_id)
        if not snapshot:
            return JSONResponse(status_code=404, content={"error": "图谱尚未生成或不可用"})

        timeline = create_semantic_timeline(snapshot)
        return timeline
    except Exception as e:
        return JSONResponse(
            status_code=500,
            content={"error": f"获取语义时序失败: {str(e)}"}
        )


@app.post("/api/video_jobs", response_model=JobCreateResp)
async def create_job_json(body: JobCreateBody):
    if not body or not body.video_url:
        raise HTTPException(status_code=400, detail="video_url required")

    job_id = str(uuid.uuid4())

    # 记忆域统一为 demo::<env_tag>
    memory_domain = _demo_memory_domain()
    # URL 场景：先用 URL path 生成临时 scope（probe 后在 runner 内稳定化）
    scope = _provisional_hash_from_url(body.video_url)

    job_store.create(job_id, user_id=body.user_id or "demo_user", domain=memory_domain, scope=scope)

    async def _runner():
        cfg = OrchestratorConfig(
            video_path=body.video_url,
            user_id=job_store.get(job_id).user_id or "demo_user",
            domain=memory_domain,
            scope=scope,
        )
        await orchestrator.run(job_id, cfg)

    asyncio.create_task(_runner())
    return JobCreateResp(job_id=job_id)


@app.post("/api/video_jobs/upload", response_model=JobCreateResp)
async def create_job_upload(file: UploadFile = File(...)):
    job_id = str(uuid.uuid4())

    # 将上传的文件保存到临时目录
    os.makedirs(".artifacts/demo_uploads", exist_ok=True)
    local_path = os.path.join(".artifacts/demo_uploads", f"{job_id}_{file.filename}")
    content = await file.read()
    with open(local_path, "wb") as f:
        f.write(content)

    # 统一记忆域与 Scope（视频哈希）
    memory_domain = _demo_memory_domain()
    scope = _video_hash_from_bytes(content)
    job_store.create(job_id, user_id="demo_user", domain=memory_domain, scope=scope)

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
            domain=memory_domain,
            scope=scope,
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


@app.get("/api/video_jobs/{job_id}/cached_ctx")
async def get_cached_ctx(job_id: str):
    """返回 demo 缓存中的 routing_ctx 与 perf 报告，便于前端恢复上下文。

    兼容：当传入的是视频名而非 job_id 时，也尝试直接返回同名 snapshot。
    """
    import os, json
    base = os.path.join("demo", ".artifacts", "backend", "memorization")
    out: Dict[str, Any] = {"job_id": job_id}
    # routing ctx
    try:
        p = os.path.join(base, "cache", job_id, "routing_ctx.json")
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                out["routing_ctx"] = json.load(f)
        else:
            out["routing_ctx"] = None
    except Exception:
        out["routing_ctx"] = None
    # perf report
    try:
        p = os.path.join(base, "perf", f"{job_id}.json")
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                out["perf"] = json.load(f)
        else:
            out["perf"] = None
    except Exception:
        out["perf"] = None
    # snapshot: 支持按 job_id 或按视频名
    try:
        p1 = os.path.join(base, "snapshots", f"{job_id}.json")
        snap = None
        if os.path.exists(p1):
            with open(p1, "r", encoding="utf-8") as f:
                snap = json.load(f)
        # 若按 job_id 未命中，尝试按 by_job 映射找到视频名，然后再读
        if snap is None:
            try:
                idx = {}
                ip = os.path.join(base, "index.json")
                if os.path.exists(ip):
                    with open(ip, "r", encoding="utf-8") as fr:
                        idx = json.load(fr) or {}
                by_job = (idx.get("by_job") or {}) if isinstance(idx, dict) else {}
                vname = by_job.get(job_id)
                if vname:
                    p2 = os.path.join(base, "snapshots", f"{vname}.json")
                    if os.path.exists(p2):
                        with open(p2, "r", encoding="utf-8") as f2:
                            snap = json.load(f2)
            except Exception:
                pass
        # 兜底：允许 job_id 实际就是视频名
        if snap is None and os.path.exists(p1) is False:
            p3 = os.path.join(base, "snapshots", f"{job_id}.json")
            if os.path.exists(p3):
                with open(p3, "r", encoding="utf-8") as f3:
                    snap = json.load(f3)
        out["snapshot"] = snap
    except Exception:
        out["snapshot"] = None
    return out


@app.get("/api/cached_jobs")
async def list_cached_jobs():
    """枚举 demo 缓存中的已完成作业（按视频名）。"""
    import os, json, time
    base = os.path.join("demo", ".artifacts", "backend", "memorization")
    snaps = os.path.join(base, "snapshots")
    index_path = os.path.join(base, "index.json")

    items = []
    by_name = {}
    by_job = {}
    try:
        if os.path.exists(index_path):
            with open(index_path, "r", encoding="utf-8") as f:
                idx = json.load(f) or {}
                by_name = idx.get("by_name") or {}
                by_job = idx.get("by_job") or {}
    except Exception:
        by_name, by_job = {}, {}

    if os.path.isdir(snaps):
        for fn in os.listdir(snaps):
            if not fn.endswith(".json"):
                continue
            path = os.path.join(snaps, fn)
            try:
                stat = os.stat(path)
                with open(path, "r", encoding="utf-8") as f:
                    data = json.load(f) or {}
                # 识别视频名与 job_id
                video_name = os.path.splitext(fn)[0]
                job_id = None
                # 优先使用 index 映射
                if video_name in by_name:
                    job_id = by_name.get(video_name)
                # 或从文件内容推断
                if not job_id:
                    job_id = (data.get("scope") or {}).get("session_id") or None
                # 提取 scope（如果在 routing_ctx 中）
                scope_val = None
                try:
                    rctx = data.get("routing_ctx") or {}
                    scope_val = rctx.get("memory_scope")
                except Exception:
                    scope_val = None
                # 粗略统计
                node_cnt = len(data.get("nodes") or [])
                edge_cnt = len(data.get("edges") or [])
                items.append({
                    "video_name": video_name,
                    "job_id": job_id,
                    "scope": scope_val,
                    "nodes": node_cnt,
                    "edges": edge_cnt,
                    "mtime": int(stat.st_mtime),
                })
            except Exception:
                continue
    # 去重：同名只保留最新 mtime
    latest = {}
    for it in items:
        k = it.get("video_name")
        if not k:
            continue
        if k not in latest or int(it.get("mtime") or 0) > int(latest[k].get("mtime") or 0):
            latest[k] = it
    # 返回按修改时间排序的列表
    out = sorted(latest.values(), key=lambda x: -int(x.get("mtime") or 0))
    return {"items": out}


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
    mode: Optional[str] = None  # 'fast' | 'react'
    show_reasoning: Optional[bool] = None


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
                "memory_scope": getattr(job, 'scope', None),
                "user_id": job.user_id or "demo_user",
            }
    # pass mode and show_reasoning in scope
    if body.mode:
        scope = scope or {}
        scope["mode"] = body.mode
    if body.show_reasoning is not None:
        scope = scope or {}
        scope["show_reasoning"] = bool(body.show_reasoning)
    if scope is None:
        scope = {
            "memory_domain": _demo_memory_domain(),
            "user_id": "demo_user",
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
                "memory_scope": getattr(job, 'scope', None),
                "user_id": job.user_id or "demo_user",
            }
    if scope is None:
        scope = {
            "memory_domain": _demo_memory_domain(),
            "user_id": "demo_user",
        }

    async def event_stream():
        import json
        from fastapi.encoders import jsonable_encoder

        try:
            # 获取流式响应生成器
            async for chunk in agent.chat_stream(
                job_id=body.job_id,
                message=body.message,
                scope={**(scope or {}), **({"mode": body.mode} if body.mode else {}), **({"show_reasoning": bool(body.show_reasoning)} if body.show_reasoning is not None else {})}
            ):
                # 透传全部事件类型（start/thinking/search/search_result/planning/executing/content/complete/error）
                ev_type = chunk.get("type") or "message"
                # 兼容旧前端：不再使用 'end'，统一使用 'complete'
                if ev_type == "end":
                    ev_type = "complete"
                payload = json.dumps(jsonable_encoder({**chunk, "type": ev_type}), ensure_ascii=False)
                yield f"event: {ev_type}\n"
                yield f"data: {payload}\n\n"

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


class PerformanceTestBody(BaseModel):
    job_id: Optional[str] = None
    max_queries: Optional[int] = 5
    expand_graph: Optional[bool] = True  # 默认开启图扩展


@app.post("/api/performance/test")
async def run_performance_test(body: PerformanceTestBody):
    """
    运行真实的记忆系统性能测试

    基于预设查询词进行真实检索，计算 P@K, R@K, MRR, nDCG 等指标
    """
    try:
        scope: Dict[str, Any] | None = None
        if body.job_id:
            job = job_store.get(body.job_id)
            if job:
                scope = {
                    "run_id": body.job_id,
                    "memory_domain": job.domain or "demo_domain",
                    "memory_scope": getattr(job, 'scope', None),
                    "user_id": job.user_id or "demo_user",
                }

        # 运行性能测试
        metrics = await performance_evaluator.run_performance_test(
            scope=scope,
            max_queries=body.max_queries or 5,
            expand_graph=body.expand_graph if body.expand_graph is not None else True  # 默认开启图扩展
        )

        # 返回性能指标
        return {
            "pAt1": metrics.p_at_1,
            "pAt5": metrics.p_at_5,
            "rAt10": metrics.r_at_10,
            "mrr": metrics.mrr,
            "ndcg": metrics.ndcg,
            "map": metrics.map_score,
            "latency": metrics.avg_latency_ms,
            "hitRate": metrics.hit_rate,
            "kendallTau": 0.0,  # 暂时设为0，后续可实现
            "queryCount": metrics.total_queries,
            "avgPrecision": metrics.p_at_5,
            "avgRecall": metrics.r_at_10,
            "quality": metrics.quality,
            "isRealData": performance_evaluator.memory_service is not None and performance_evaluator.is_connected,
            "isConnected": performance_evaluator.memory_service is not None and performance_evaluator.is_connected,
            "totalHits": metrics.total_hits
        }

    except Exception as e:
        raise HTTPException(status_code=500, detail=f"性能测试失败: {str(e)}")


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
