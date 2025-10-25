from __future__ import annotations

import asyncio
import json
import os

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig


def test_trace_id_and_timeline_in_summary_and_sampling_log(tmp_path):
    cfg = OrchestratorConfig(concurrency=1, max_retries=1, backoff_base_ms=1, backoff_max_ms=2, summary_sample=1.0)
    orch = Orchestrator(cfg)

    def probe(ctx):
        return {"ok": True}

    def report(ctx):
        return {"ok": True}

    orch.define_dag([
        ("probe", probe, []),
        ("report", report, ["probe"]),
    ])

    log_path = tmp_path / "agent.jsonl"
    extra_ctx = {"sampling_log": {"enabled": True, "path": str(log_path), "sample_rate": 1.0, "max_bytes": 5_000_000}}
    res = asyncio.run(orch.process_video("/tmp/video.mp4", extra_ctx=extra_ctx))
    assert res["ok"] is True
    summary = res["summary"]
    assert "trace_id" in summary and isinstance(summary["trace_id"], str)
    assert "run_started_at" in summary and "run_finished_at" in summary and "run_latency_ms" in summary
    # per-step timeline
    assert "step_probe" in summary and "t_start" in summary["step_probe"] and "t_end" in summary["step_probe"]

    # sampling log has one record with trace_id
    assert os.path.exists(log_path)
    with open(log_path, "r", encoding="utf-8") as f:
        line = f.readline()
    rec = json.loads(line)
    assert rec.get("ok") is True
    assert rec.get("trace_id") == summary["trace_id"]
    assert rec.get("run_latency_ms") == summary["run_latency_ms"]

