from __future__ import annotations

from dataclasses import asdict
from typing import Any, Awaitable, Callable, Dict, List, Tuple

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig


PipelineRunner = Callable[[str, Dict[str, Any]], Awaitable[Dict[str, Any]]]


def default_dag() -> List[Tuple[str, Callable[[Dict[str, Any]], Any], List[str]]]:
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


def _pipeline_cfg(cfg: Dict[str, Any]) -> Dict[str, Any]:
    pipe_cfg = cfg.get("pipeline") if isinstance(cfg.get("pipeline"), dict) else {}
    return pipe_cfg or {}


def build_orchestrator(cfg: Dict[str, Any]) -> Tuple[Orchestrator, OrchestratorConfig]:
    pipe_cfg = _pipeline_cfg(cfg)
    rate_limit = float(pipe_cfg.get("rate_limit_per_sec", 0) or 0)
    step_timeout = pipe_cfg.get("step_timeout_ms")
    orch_cfg = OrchestratorConfig(
        concurrency=int(pipe_cfg.get("concurrency", 1)),
        parallel_videos=int(pipe_cfg.get("parallel_videos", 1)),
        max_retries=int(pipe_cfg.get("max_retries", 2)),
        backoff_base_ms=int(pipe_cfg.get("backoff_base_ms", 200)),
        backoff_max_ms=int(pipe_cfg.get("backoff_max_ms", 1500)),
        cache_dir=str(pipe_cfg.get("cache_dir", ".cache/memorization")),
        artifacts_dir=str(pipe_cfg.get("artifacts_dir", ".artifacts/memorization")),
        summary_enabled=bool(pipe_cfg.get("summary_enabled", True)),
        summary_sample=float(pipe_cfg.get("summary_sample", 1.0)),
        step_timeout_ms=int(step_timeout) if step_timeout is not None else None,
        queue_maxsize=int(pipe_cfg.get("queue_maxsize", 64)),
        rate_limit_per_sec=rate_limit if rate_limit > 0 else None,
    )
    orch = Orchestrator(orch_cfg)
    orch.define_dag(default_dag())
    return orch, orch_cfg


def extract_sampling_log(cfg: Dict[str, Any]) -> Dict[str, Any]:
    pipe_cfg = _pipeline_cfg(cfg)
    return (pipe_cfg.get("sampling_log") or {}) if isinstance(pipe_cfg.get("sampling_log"), dict) else {}


def build_pipeline_runner(
    cfg: Dict[str, Any],
    *,
    extra_ctx_provider: Callable[[Dict[str, Any]], Dict[str, Any]] | None = None,
) -> PipelineRunner:
    orch, orch_cfg = build_orchestrator(cfg)
    sampling_log = extract_sampling_log(cfg)
    base_extra_ctx = {"sampling_log": sampling_log, "orchestrator_config": asdict(orch_cfg)}

    async def _runner(video_path: str, routing_ctx: Dict[str, Any]) -> Dict[str, Any]:
        extra_ctx = dict(base_extra_ctx)
        if extra_ctx_provider:
            provided = extra_ctx_provider(routing_ctx)
            if isinstance(provided, dict):
                extra_ctx.update(provided)
        return await orch.process_video(video_path, routing_ctx=routing_ctx, extra_ctx=extra_ctx)

    return _runner
