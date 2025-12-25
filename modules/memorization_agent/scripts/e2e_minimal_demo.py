from __future__ import annotations

import argparse
import asyncio
import os
from dataclasses import asdict

from modules.memorization_agent.application.config import load_memorization_config, build_routing_ctx
from modules.memorization_agent.application.memory_config import resolve_memory_api_url
from modules.memorization_agent.application.pipeline_runner import build_orchestrator, extract_sampling_log


def main():
    ap = argparse.ArgumentParser(description="Minimal E2E demo for Memorization Agent")
    ap.add_argument("video", help="Path to a video file")
    ap.add_argument("--config", default=None, help="Path to memorization.config.yaml")
    ap.add_argument("--summary-out", default=None, help="Write summary JSON to this path")
    args = ap.parse_args()

    cfg = load_memorization_config(args.config)
    orch, orch_cfg = build_orchestrator(cfg)

    # routing ctx: derive three keys if rules matched (simplified)
    routing_ctx = build_routing_ctx(cfg, args.video)

    sampling_log = extract_sampling_log(cfg)
    extra_ctx = {"sampling_log": sampling_log, "orchestrator_config": asdict(orch_cfg)}
    memory_api_url = resolve_memory_api_url(cfg)
    if memory_api_url:
        extra_ctx["memory_api_url"] = memory_api_url
    res = asyncio.run(orch.process_video(args.video, routing_ctx=routing_ctx, extra_ctx=extra_ctx))
    print("OK:", res.get("ok"))
    print("Summary:", res.get("summary"))
    if args.summary_out:
        import json, os
        os.makedirs(os.path.dirname(args.summary_out) or ".", exist_ok=True)
        with open(args.summary_out, "w", encoding="utf-8") as f:
            json.dump(res.get("summary"), f, ensure_ascii=False, indent=2)
        print(f"Summary written to {args.summary_out}")


if __name__ == "__main__":
    main()
