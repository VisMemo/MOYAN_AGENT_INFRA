from __future__ import annotations

import asyncio
import json
from typing import Any, Dict

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig


def test_orchestrator_sampling_log(tmp_path):
    cfg = OrchestratorConfig(concurrency=1, summary_enabled=True, summary_sample=1.0)
    orch = Orchestrator(cfg)

    def good(ctx: Dict[str, Any]):
        return {"ok": True}

    orch.define_dag([
        ("probe", good, []),
        ("report", good, ["probe"]),
    ])

    path = tmp_path / "slog.jsonl"
    res = asyncio.run(orch.process_video("/dev/null", extra_ctx={"sampling_log": {"enabled": True, "path": str(path), "sample_rate": 1.0}}))
    assert res["ok"] is True
    # verify log file written
    with open(path, "r", encoding="utf-8") as f:
        line = f.readline()
        obj = json.loads(line)
        assert obj.get("ok") is True and obj.get("video_path") == "/dev/null"

