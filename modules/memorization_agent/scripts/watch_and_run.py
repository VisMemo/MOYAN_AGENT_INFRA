from __future__ import annotations

"""
Watch directories for new videos and run the memorization pipeline per file.

Behaviors:
- Loads YAML config (memorization.config.yaml)
- Uses build_routing_ctx() to derive per-file routing context (统一注入参数)
- Defines the same DAG as e2e_minimal_demo
- Processes detected stable files sequentially（简化实现）
"""

import argparse
import asyncio
import os
from typing import Any, Dict

from modules.memorization_agent.application.config import (
    load_memorization_config,
    build_routing_ctx,
)
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application.watcher import FileWatcher, WatchTask
from modules.memorization_agent.application import pipeline_steps as steps


def define_default_dag():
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


def main():
    ap = argparse.ArgumentParser(description="Watch paths and run memorization pipeline for new videos")
    ap.add_argument("--config", default=None, help="Path to memorization.config.yaml")
    ap.add_argument("--once", action="store_true", help="Scan once then exit")
    args = ap.parse_args()

    cfg = load_memorization_config(args.config)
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
    orch.define_dag(define_default_dag())

    # watcher settings
    wcfg = cfg.get("watcher", {}) or {}
    paths = wcfg.get("paths", ["."])
    patterns = wcfg.get("patterns", ["*.mp4", "*.mov", "*.mkv"])  # sensible defaults
    ignore = wcfg.get("ignore", ["*.partial", "*.tmp"])
    stability = int(wcfg.get("stability_window_sec", 5))
    dedup_size = int(wcfg.get("dedup_cache_size", 1000))

    watcher = FileWatcher(
        paths,
        patterns=patterns,
        ignore=ignore,
        stability_window_sec=stability,
        dedup_cache_size=dedup_size,
        state_file=wcfg.get("state_file"),
        state_save_interval_sec=int(wcfg.get("state_save_interval_sec", 5)),
    )

    async def handle(video_path: str) -> Dict[str, Any]:
        routing_ctx = build_routing_ctx(cfg, video_path)
        # pass sampling_log config to pipeline ctx
        pipe_cfg = (cfg.get("pipeline") or {}) if isinstance(cfg.get("pipeline"), dict) else {}
        sampling_log = (pipe_cfg.get("sampling_log") or {}) if isinstance(pipe_cfg.get("sampling_log"), dict) else {}
        res = await orch.process_video(video_path, routing_ctx=routing_ctx, extra_ctx={"sampling_log": sampling_log})
        # res doesn't carry ctx; sampling_log is used inside pipeline via ctx; here just return result
        return res

    def on_task(t: WatchTask) -> None:
        print(f"[Watcher] Detected stable file: {t.video_path} ({t.size_bytes} bytes)")
        try:
            res = asyncio.run(handle(t.video_path))
            print("[Pipeline] OK:", res.get("ok"))
            print("[Pipeline] Summary:", res.get("summary"))
        except Exception as e:
            print("[Pipeline] ERROR:", e)

    if args.once:
        for task in watcher.scan_once():
            on_task(task)
        return
    else:
        watcher.run(on_task)


if __name__ == "__main__":
    main()
