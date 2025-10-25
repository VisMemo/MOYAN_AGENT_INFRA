from __future__ import annotations

import asyncio
from typing import Any, Dict

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application.metrics import metrics_text


def test_orchestrator_exception_metrics():
    cfg = OrchestratorConfig(concurrency=1, max_retries=1)
    orch = Orchestrator(cfg)

    def good(ctx: Dict[str, Any]):
        return {"ok": True}

    def bad(ctx: Dict[str, Any]):
        raise RuntimeError("boom")

    orch.define_dag([
        ("probe", good, []),
        ("bad", bad, ["probe"]),
    ])

    res = asyncio.run(orch.process_video("/dev/null"))
    assert res["ok"] is False
    text = metrics_text()
    assert "mema_step_failures_total{step=\"bad\"}" in text or "mema_step_exception_total{step=\"bad\"" in text

