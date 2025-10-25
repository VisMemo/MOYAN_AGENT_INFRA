from __future__ import annotations

import argparse
import os
import asyncio

from modules.memorization_agent.application.config import load_memorization_config, build_routing_ctx
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application import pipeline_steps as steps


def main():
    ap = argparse.ArgumentParser(description="Minimal E2E demo for Memorization Agent")
    ap.add_argument("video", help="Path to a video file")
    ap.add_argument("--config", default=None, help="Path to memorization.config.yaml")
    ap.add_argument("--summary-out", default=None, help="Write summary JSON to this path")
    args = ap.parse_args()

    cfg = load_memorization_config(args.config)
    pipe_cfg = (cfg.get("pipeline") or {}) if isinstance(cfg.get("pipeline"), dict) else {}
    orch_cfg = OrchestratorConfig(
        concurrency=int(pipe_cfg.get("concurrency", 1)),
        parallel_videos=int(pipe_cfg.get("parallel_videos", 1)),
        max_retries=int(pipe_cfg.get("max_retries", 2)),
        backoff_base_ms=int(pipe_cfg.get("backoff_base_ms", 200)),
        backoff_max_ms=int(pipe_cfg.get("backoff_max_ms", 1500)),
        cache_dir=str(pipe_cfg.get("cache_dir", ".cache/memorization")),
        artifacts_dir=str(pipe_cfg.get("artifacts_dir", ".artifacts/memorization")),
        summary_enabled=True,
        summary_sample=float(pipe_cfg.get("summary_sample", 1.0)),
        queue_maxsize=int(pipe_cfg.get("queue_maxsize", 64)),
        rate_limit_per_sec=(float(pipe_cfg.get("rate_limit_per_sec", 0)) or None),
    )
    orch = Orchestrator(orch_cfg)

    # routing ctx: derive three keys if rules matched (simplified)
    routing_ctx = build_routing_ctx(cfg, args.video)

    # define DAG: probe→slice→vision(+optional audio)→fusion→build_graph→write_memory→report
    dag = [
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
    orch.define_dag(dag)

    # assemble ctx and run (pass sampling_log cfg if present)
    sampling_log = (pipe_cfg.get("sampling_log") or {}) if isinstance(pipe_cfg.get("sampling_log"), dict) else {}
    extra_ctx = {"sampling_log": sampling_log, "orchestrator_config": orch_cfg.__dict__}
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
