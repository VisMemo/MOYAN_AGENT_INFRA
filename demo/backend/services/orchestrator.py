from __future__ import annotations

"""
Orchestrator：将 Notebook 02 的步骤以“原样调用”的方式串接。
这里不改算法，仅作：
- 环境准备/上下文构建（与 NB02 对齐）
- 步骤顺序/开关（probe→slice→vision→audio→fusion→build_graph→semantic_enhance→merge_and_map→write_memory）
- 事件发布（step_start/step_end/progress/final_summary）

注：真正的算法代码在 Experiment/02 中，后续会直接从笔记本 cell 粘贴到 demo/backend/services/nb02_runner.py
"""

import asyncio
from dataclasses import dataclass
from typing import Optional, Dict, Any

from .job_store import JobStore, JobStatus
from .event_bus import EventBus
from .nb02_runner import NB02Context, run_pipeline_minimal, build_graph_snapshot


@dataclass
class OrchestratorConfig:
    video_path: str
    user_id: str = "demo_user"
    domain: str = "demo_domain"
    scope: str | None = None  # memory_scope / video_hash


class Orchestrator:
    def __init__(self, *, job_store: JobStore, events: EventBus) -> None:
        self.job_store = job_store
        self.events = events
        self._ctx_map: Dict[str, NB02Context] = {}

    async def run(self, job_id: str, cfg: OrchestratorConfig) -> None:
        self.job_store.update(job_id, status=JobStatus.running)
        await self.events.publish(job_id, {"event": "started", "job_id": job_id})

        try:
            ctx = await run_pipeline_minimal(
                job_id=job_id,
                video_path=cfg.video_path,
                callbacks=self._mk_callbacks(job_id),
                user_id=cfg.user_id,
                domain=cfg.domain,
                scope=cfg.scope,
            )
            self._ctx_map[job_id] = ctx
            # 提取性能数据并传递给job - 修复：直接传递perf_report作为metrics
            perf_report = ctx.ctx.get("_perf_report", {})
            metrics = perf_report if perf_report else {}
            self.job_store.update(job_id, status=JobStatus.done, progress=100, current_step="done", metrics=metrics)
            await self.events.publish(job_id, {"event": "finished", "job_id": job_id})
        except Exception as e:
            self.job_store.update(job_id, status=JobStatus.failed, error=str(e))
            await self.events.publish(job_id, {"event": "failed", "job_id": job_id, "error": str(e)})

    async def get_graph_snapshot(self, job_id: str) -> Optional[Dict[str, Any]]:
        ctx = self._ctx_map.get(job_id)
        if not ctx:
            # 若内存中没有上下文，尝试从磁盘快照恢复（优先 demo 路径，其次旧路径），避免前端刷新后丢失
            try:
                import os, json
                demo_snap_path = os.path.join("demo", ".artifacts", "backend", "memorization", "snapshots", f"{job_id}.json")
                legacy_snap_path = os.path.join(".artifacts", "memorization", "snapshots", f"{job_id}.json")
                snap_path = demo_snap_path if os.path.exists(demo_snap_path) else legacy_snap_path
                if os.path.exists(snap_path):
                    with open(snap_path, "r", encoding="utf-8") as f:
                        snapshot = json.load(f)
                    # 仍然拼上 scope 以便前端展示
                    job = self.job_store.get(job_id)
                    if job:
                        snapshot.setdefault("scope", {})["session_id"] = job_id
                        if job.user_id:
                            snapshot["scope"]["user_id"] = job.user_id
                        if job.domain:
                            snapshot["scope"]["domain"] = job.domain
                    # 可选：视觉资源在没有 ctx 的情况下无法生成，忽略 visualization
                    snapshot.setdefault("visualization", {})
                    return snapshot
            except Exception:
                pass
            return None
        snapshot = build_graph_snapshot(ctx)
        try:
            if "visualization" not in ctx.ctx:
                from .graph_viz import generate_visual_outputs

                ctx.ctx["visualization"] = generate_visual_outputs(ctx.ctx, job_id)
        except Exception:
            ctx.ctx.setdefault("visualization", {})
        snapshot["visualization"] = ctx.ctx.get("visualization", {})
        job = self.job_store.get(job_id)
        if job:
            snapshot.setdefault("scope", {})["session_id"] = job_id
            if job.user_id:
                snapshot["scope"]["user_id"] = job.user_id
            if job.domain:
                snapshot["scope"]["domain"] = job.domain
        return snapshot

    async def create_job(
        self,
        video_url: str,
        user_id: str,
        domain: str
    ) -> str:
        """
        创建并启动一个视频处理任务
        """
        import uuid
        job_id = f"job_{uuid.uuid4().hex[:12]}"

        self.job_store.create(job_id, user_id=user_id, domain=domain)

        cfg = OrchestratorConfig(
            video_path=video_url,
            user_id=user_id,
            domain=domain
        )

        asyncio.create_task(self.run(job_id, cfg))

        return job_id

    # ---
    def _mk_callbacks(self, job_id: str):
        job = self.job_store.get(job_id)
        events = self.events
        store = self.job_store

        class _CB:
            async def on_step_start(self, name: str):
                store.update(job_id, current_step=name)
                await events.publish(job_id, {"event": "step_start", "name": name})

            async def on_step_end(self, name: str, duration_ms: float, meta: Dict[str, Any] | None = None):
                await events.publish(job_id, {"event": "step_end", "name": name, "duration_ms": duration_ms, "meta": meta or {}})

            async def on_progress(self, value: int):
                store.update(job_id, progress=max(0, min(100, int(value))))
                await events.publish(job_id, {"event": "progress", "value": value})

            async def on_step_tick(self, name: str, elapsed_ms: float):
                # 可选：长步骤心跳，让前端知道仍在运行
                await events.publish(job_id, {"event": "step_tick", "name": name, "elapsed_ms": elapsed_ms})

            async def on_log(self, message: str):
                await events.publish(job_id, {"event": "log", "message": message})

        return _CB()
