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
from dataclasses import asdict
from typing import Any, Dict

from modules.memorization_agent.application.config import (
    load_memorization_config,
    build_routing_ctx,
)
from modules.memorization_agent.application.memory_config import resolve_memory_api_url
from modules.memorization_agent.application.pipeline_runner import build_orchestrator, extract_sampling_log
from modules.memorization_agent.application.watcher import FileWatcher, WatchTask


def main():
    ap = argparse.ArgumentParser(description="Watch paths and run memorization pipeline for new videos")
    ap.add_argument("--config", default=None, help="Path to memorization.config.yaml")
    ap.add_argument("--once", action="store_true", help="Scan once then exit")
    args = ap.parse_args()

    cfg = load_memorization_config(args.config)
    orch, orch_cfg = build_orchestrator(cfg)
    sampling_log = extract_sampling_log(cfg)
    memory_api_url = resolve_memory_api_url(cfg)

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
        extra_ctx: Dict[str, Any] = {
            "sampling_log": sampling_log,
            "orchestrator_config": asdict(orch_cfg),
        }
        if memory_api_url:
            extra_ctx["memory_api_url"] = memory_api_url
        res = await orch.process_video(video_path, routing_ctx=routing_ctx, extra_ctx=extra_ctx)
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
