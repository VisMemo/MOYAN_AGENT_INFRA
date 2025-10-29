from __future__ import annotations

"""
NB02 Runner：
- 仅做最薄包装以承接 Notebook 02 的粘贴代码。
- 本文件中提供：
  1) 环境初始化占位（setup_env_from_nb02）
  2) SystemPerformanceMonitor 最小替身（可后续用 NB02 的实现替换）
  3) run_pipeline_minimal：按 NB02 步骤顺序调用 pipeline_steps（不改算法）
  4) build_graph_snapshot：将 VG 节点/边与 step_build_graph 统计组装为前端需要的 JSON

后续步骤：把 Experiment/02_System_Performance_Validation.ipynb 中的对应 cell 原样粘贴替换这里的占位实现。
"""

import time
import asyncio
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional
import os


# --- 占位：与 NB02 一致的上下文数据结构 ---
@dataclass
class NB02Context:
    ctx: Dict[str, Any]


# --- 占位：环境准备（后续用 NB02 Cell 粘贴替换） ---
def setup_env_from_nb02() -> None:
    """按 NB02 笔记本的思路进行最小环境准备（不触碰算法）。

    - 解析 Project Root（包含 modules/ 的目录）并插入 sys.path
    - 加载常见 .env（modules/memory/config/.env、modules/memorization_agent/config/.env、仓库根 .env）
    - 设置 LLM 调试相关的环境变量（与 NB02 对齐），并尽量避免在导入时做昂贵初始化
    """
    import os
    import sys
    from pathlib import Path
    try:
        from dotenv import load_dotenv  # type: ignore
    except Exception:
        load_dotenv = None  # 环境中缺失时忽略

    cwd = Path.cwd()
    project_root = cwd
    # 逐级向上查找包含 modules 目录的位置
    while project_root.parent != project_root:
        if (project_root / "modules").exists():
            break
        project_root = project_root.parent

    if str(project_root) not in sys.path:
        sys.path.insert(0, str(project_root))

    # 加载 env 文件（若存在）
    env_paths = [
        project_root / "modules" / "memory" / "config" / ".env",
        project_root / "modules" / "memorization_agent" / "config" / ".env",
        project_root / ".env",
    ]
    if load_dotenv is not None:
        for p in env_paths:
            if p.exists():
                try:
                    load_dotenv(str(p), override=False)
                except Exception:
                    pass

    # LLM 调试开关（Notebook 同步）
    os.environ.setdefault("LLM_DEBUG", "1")
    os.environ.setdefault("LLM_BASE_URL", "https://open.bigmodel.cn/api/coding/paas/v4/chat/completions")

    # 尝试降低 LLM 适配器日志噪音（若模块存在）
    try:
        import importlib
        import logging
        _llm_adapter = importlib.import_module("modules.memory.application.llm_adapter")
        importlib.reload(_llm_adapter)
        logging.getLogger("modules.memory.application.llm_adapter").setLevel(logging.WARNING)
    except Exception:
        pass


# --- 占位：SystemPerformanceMonitor（后续粘贴 NB02 完整实现） ---
@dataclass
class StepPerformanceMetric:
    step_name: str
    start_time: float
    end_time: float
    duration_ms: float
    memory_before_mb: float
    memory_after_mb: float
    memory_delta_mb: float
    status: str
    error: Optional[str] = None
    metadata: Optional[Dict[str, Any]] = None


class SystemPerformanceMonitor:
    def __init__(self) -> None:
        self.system_metrics: List[StepPerformanceMetric] = []
        self._step_contexts: Dict[str, Dict[str, Any]] = {}

    def start_step(self, step_name: str, **kwargs) -> None:
        import psutil  # type: ignore
        process = psutil.Process()
        start_time = time.perf_counter()
        memory_before = process.memory_info().rss / 1024 / 1024
        self._step_contexts[step_name] = {
            "start_time": start_time,
            "memory_before": memory_before,
            "metadata": kwargs,
        }

    def end_step(self, step_name: str, **kwargs) -> StepPerformanceMetric | None:
        import psutil  # type: ignore
        process = psutil.Process()
        if step_name not in self._step_contexts:
            return None
        ctx = self._step_contexts.pop(step_name)
        end_time = time.perf_counter()
        memory_after = process.memory_info().rss / 1024 / 1024
        duration_ms = (end_time - ctx["start_time"]) * 1000
        memory_delta = memory_after - ctx["memory_before"]
        metric = StepPerformanceMetric(
            step_name=step_name,
            start_time=ctx["start_time"],
            end_time=end_time,
            duration_ms=duration_ms,
            memory_before_mb=ctx["memory_before"],
            memory_after_mb=memory_after,
            memory_delta_mb=memory_delta,
            status=kwargs.get("status", "success"),
            error=kwargs.get("error"),
            metadata={**(ctx.get("metadata") or {}), **kwargs},
        )
        self.system_metrics.append(metric)
        return metric


# --- 核心：按 NB02 顺序调用 pipeline_steps（不改算法） ---
async def run_pipeline_minimal(*, job_id: str, video_path: str, callbacks, user_id: Optional[str] = None, domain: Optional[str] = None) -> NB02Context:
    setup_env_from_nb02()

    # 这里不用重写算法，直接调用已有的 pipeline_steps
    from modules.memorization_agent.application import pipeline_steps as steps

    monitor = SystemPerformanceMonitor()
    await callbacks.on_log("🚀 开始执行完整流水线性能测试...")
    await callbacks.on_log("🎬 开始执行完整记忆流水线 (ctx 模式)...")
    ctx: Dict[str, Any] = {"video_path": video_path}
    # DEMO: 通过环境变量控制采样 FPS，降低处理耗时（不改算法，仅传 routing_ctx）
    try:
        demo_fps = float(os.getenv("DEMO_FPS", "0.5"))
    except Exception:
        demo_fps = 0.5
    ctx["routing_ctx"] = {
        "fps": demo_fps,
        "run_id": job_id,
        "session_id": job_id,
        "memory_domain": domain or "demo_domain",
        "user_id": [user_id] if user_id else ["demo_user"],
    }

    skip_write = str(os.getenv("DEMO_SKIP_WRITE", "")).lower() in ("1", "true", "yes")
    sequence = [
        ("probe", steps.step_probe),
        ("slice", steps.step_slice),
        ("vision", steps.step_vision),
        ("audio", getattr(steps, "step_audio", None)),
        ("fusion", steps.step_fusion),
        ("build_graph", steps.step_build_graph),
        ("semantic_enhance", getattr(steps, "step_semantic_enhance", None)),
        ("merge_and_map", getattr(steps, "step_merge_and_map", None)),
        ("write_memory", None if skip_write else steps.step_write_memory),
    ]

    total = len([1 for _, fn in sequence if callable(fn)])
    completed_steps = 0

    loop = asyncio.get_running_loop()
    import traceback
    for name, fn in sequence:
        if not callable(fn):
            continue
        await callbacks.on_step_start(name)
        await callbacks.on_log(_build_step_start_message(name))
        monitor.start_step(name)
        start = time.perf_counter()
        out = None
        if name == "write_memory":
            # 异步步骤：并行发送心跳
            async def _ticker():
                while True:
                    await asyncio.sleep(0.5)
                    if hasattr(callbacks, "on_step_tick"):
                        await callbacks.on_step_tick(name, (time.perf_counter() - start) * 1000)
            ticker = asyncio.create_task(_ticker())
            try:
                out = await fn(ctx)
            finally:
                ticker.cancel()
        else:
            # 同步步骤：在线程池执行并发送心跳
            def _run():
                return fn(ctx)
            fut = loop.run_in_executor(None, _run)
            try:
                while True:
                    done_tasks, _ = await asyncio.wait({fut}, timeout=0.5)
                    if done_tasks:
                        out = fut.result()
                        break
                    if hasattr(callbacks, "on_step_tick"):
                        await callbacks.on_step_tick(name, (time.perf_counter() - start) * 1000)
            except Exception as e:
                # 记录并抛出带 step 的错误信息，便于前端定位
                tb = traceback.format_exc()
                try:
                    await callbacks.on_step_end(name, 0.0, meta={"error": str(e)})
                except Exception:
                    pass
                raise RuntimeError(f"[step={name}] {e}\n{tb}") from e
        metric = monitor.end_step(name, output=bool(out))
        normalized = _normalize_step_output(name, out)
        if normalized is not None:
            ctx[name] = normalized
        dur = (metric.duration_ms if metric else 0.0)
        completed_steps += 1
        summary = _build_step_summary(name, ctx, normalized)
        await callbacks.on_step_end(
            name,
            dur,
            meta={
                "summary": summary,
                "memory_delta_mb": (metric.memory_delta_mb if metric else None),
            },
        )
        log_text = _build_step_log(name, summary)
        if log_text:
            await callbacks.on_log(log_text)
        await callbacks.on_progress(int(completed_steps * 100.0 / total))

    # 将原始性能指标放入 ctx
    ctx["_perf_records"] = [asdict(m) for m in monitor.system_metrics]
    await callbacks.on_log(_build_final_log(ctx, completed_steps, total))
    return NB02Context(ctx=ctx)


def build_graph_snapshot(nb_ctx: NB02Context) -> Dict[str, Any]:
    ctx = nb_ctx.ctx
    vg = ctx.get("vg")
    if not vg:
        return {"nodes": [], "edges": [], "summary": {}}
    nodes_dict = getattr(vg, "nodes", {}) or {}
    edges_dict = getattr(vg, "edges", {}) or {}

    nodes = []
    for nid, node in nodes_dict.items():
        label = None
        try:
            label = (node.metadata.get("contents") or [None])[0]
        except Exception:
            label = None
        nodes.append({
            "id": int(nid),
            "type": getattr(node, "type", "unknown"),
            "label": label or getattr(node, "type", "node"),
            "degree": int(getattr(node, "degree", 0)),
            "clip_id": node.metadata.get("clip_id") if getattr(node, "metadata", None) else None,
            "timestamp": node.metadata.get("timestamp") if getattr(node, "metadata", None) else None,
        })

    edges = []
    for (src, dst), weight in edges_dict.items():
        edges.append({"src": int(src), "dst": int(dst), "rel": "link", "weight": float(weight or 0.0)})

    # 复用 step_build_graph 汇总（已在 ctx 中）
    summary = ctx.get("build_graph") or {}
    return {"nodes": nodes, "edges": edges, "summary": summary}

STEP_TITLES = {
    "probe": "Step 1 视频探测",
    "slice": "Step 2 视频切片",
    "vision": "Step 3 视觉处理",
    "audio": "Step 4 音频处理",
    "fusion": "Step 5 多模态融合",
    "build_graph": "Step 6 图谱构建",
    "semantic_enhance": "Step 7 语义增强",
    "merge_and_map": "Step 8 记忆映射",
    "write_memory": "Step 8 记忆写入",
}


def _normalize_step_output(step_name: str, result: Any) -> Optional[Dict[str, Any]]:
    if isinstance(result, tuple):
        if step_name == "write_memory":
            payload = {}
            if len(result) >= 1:
                payload["ok"] = bool(result[0])
            if len(result) >= 2 and isinstance(result[1], dict):
                payload.update(result[1])
            return payload
        if len(result) == 2 and isinstance(result[1], dict):
            return dict(result[1])
        return {"result": result}
    if isinstance(result, dict):
        return result
    if result is None:
        return {}
    return {"value": result}


def _build_step_summary(step_name: str, ctx: Dict[str, Any], result: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    summary: Dict[str, Any] = {}
    if step_name == "probe":
        meta = ctx.get("meta") or {}
        summary = {
            "视频时长": f"{meta.get('duration', 0.0):.2f}s" if meta.get("duration") else "未知",
            "总帧数": meta.get("frames"),
            "原始FPS": meta.get("fps"),
            "分辨率": f"{meta.get('width')}x{meta.get('height')}" if meta.get("width") and meta.get("height") else "未知",
            "编码": meta.get("format"),
        }
    elif step_name == "slice":
        sl = ctx.get("slice") or {}
        segments = sl.get("segments") or []
        frames = sl.get("frames") or []
        summary = {
            "片段数": len(segments),
            "抽取帧数": len(frames),
            "抽帧FPS": f"{sl.get('sample_fps', 0.0):.2f}",
            "音频": "✅ 是" if sl.get("audio_b64") else "❌ 否",
        }
        if segments:
            first = segments[0]
            last = segments[-1]
            summary["首段"] = f"{first.get('start', 0.0):.3f}s - {first.get('end', 0.0):.3f}s (帧 {first.get('frame_start',0)}-{first.get('frame_end',0)})"
            summary["末段"] = f"{last.get('start', 0.0):.3f}s - {last.get('end', 0.0):.3f}s (帧 {last.get('frame_start',0)}-{last.get('frame_end',0)})"
    elif step_name == "vision":
        vision = ctx.get("vision") or {}
        id2faces = vision.get("id2faces") or {}
        face_total = sum(len(cluster or []) for cluster in id2faces.values())
        summary = {
            "人脸簇": len(id2faces),
            "人脸样本": face_total,
            "语义标签TOP": _collect_top_semantics(ctx, limit=8),
        }
    elif step_name == "audio":
        audio = ctx.get("audio") or {}
        id2audios = audio.get("id2audios") or {}
        asr_items = ctx.get("asr_memories") or []
        slice_ctx = ctx.get("slice") or {}
        summary = {
            "说话人": len(id2audios),
            "ASR片段": len(asr_items),
            "音频存在": "✅ 是" if slice_ctx.get("audio_b64") else "❌ 否",
        }
    elif step_name == "fusion":
        fusion = ctx.get("fusion") or {}
        summary = {
            "episodic节点": len(fusion.get("episodic_nodes") or []),
            "人脸链接": fusion.get("face_links"),
            "语音链接": fusion.get("voice_links"),
            "语义链接": fusion.get("semantic_links"),
        }
    elif step_name == "build_graph":
        summary = ctx.get("build_graph") or {}
        if summary:
            summary = {
                "图节点": summary.get("vg_nodes"),
                "图边": summary.get("vg_edges"),
                "图密度": f"{summary.get('graph_density', 0.0):.4f}",
                "节点类型": ", ".join(f"{k}:{v}" for k, v in (summary.get("node_types") or {}).items()),
                "关系类型": ", ".join(f"{k}:{v}" for k, v in (summary.get("edge_types") or {}).items()),
            }
    elif step_name == "semantic_enhance":
        sem = ctx.get("semantic_memories") or []
        epis = ctx.get("episodic_memories") or []
        summary = {
            "语义描述": len(sem),
            "样例": "; ".join(sem[:3]) if sem else "无",
            "episodic补充": len(epis),
        }
    elif step_name == "write_memory":
        res = result or {}
        suggestions = res.get("merge_suggestions") or []
        summary = {
            "写入成功": res.get("written"),
            "应用版本": res.get("applied_versions"),
            "合并建议": len(suggestions),
            "等价待确认": len(res.get("equivalence_pending") or []),
        }
    elif step_name == "merge_and_map":
        res = result or {}
        if res:
            summary = {k: v for k, v in res.items() if not isinstance(v, (bytes, bytearray))}
    else:
        summary = result or {}
    return {k: v for k, v in summary.items() if v not in (None, "", [], {})}


def _collect_top_semantics(ctx: Dict[str, Any], limit: int = 8) -> List[str]:
    vg = ctx.get("vg")
    if vg is None:
        return []
    nodes_map = getattr(vg, "nodes", {}) or {}
    semantic_nodes = (ctx.get("vision") or {}).get("semantic_nodes") or []
    counts: Dict[str, int] = {}
    for item in semantic_nodes:
        nid = item.get("node_id")
        node = nodes_map.get(nid)
        if not node:
            continue
        label = (node.metadata.get("contents") or [None])[0]
        if not label:
            continue
        counts[label] = counts.get(label, 0) + 1
    top = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    return [f"{label}({count})" for label, count in top]


def _build_step_start_message(step_name: str) -> str:
    title = STEP_TITLES.get(step_name, step_name)
    return f"🚀 开始执行步骤: {title}"


def _build_step_log(step_name: str, summary: Dict[str, Any]) -> str:
    if not summary:
        return ""
    title = STEP_TITLES.get(step_name, step_name)
    lines = [f"✅ {title} 完成:"]
    for key, value in summary.items():
        if isinstance(value, list):
            value = ", ".join(str(v) for v in value)
        lines.append(f"   {key}: {value}")
    return "\n".join(lines)


def _build_final_log(ctx: Dict[str, Any], completed: int, total: int) -> str:
    build_stats = ctx.get("build_graph") or {}
    write_stats = ctx.get("write_memory") or {}
    lines = ["🎉 流水线执行成功!"]
    lines.append(f"   处理状态: {completed}/{total} 步骤完成")
    if build_stats:
        lines.append(f"   图谱节点: {build_stats.get('vg_nodes')} | 图谱边: {build_stats.get('vg_edges')} | 图密度: {build_stats.get('graph_density')}")
    if write_stats:
        lines.append(f"   写入成功: {write_stats.get('written')} | 合并建议: {len(write_stats.get('merge_suggestions') or [])}")
    return "\n".join(lines)
