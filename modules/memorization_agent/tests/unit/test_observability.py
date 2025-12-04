from __future__ import annotations

import importlib
import json
from pathlib import Path

import modules.memorization_agent.application.services.observability as observability
from modules.memorization_agent.application import metrics


def test_stage_span_logs_and_metrics(tmp_path):
    importlib.reload(metrics)
    importlib.reload(observability)
    ctx: dict = {
        "routing_ctx": {"run_id": "r-test"},
        "orchestrator_config": {"artifacts_dir": tmp_path},
    }

    with observability.stage_span("build_graph", ctx=ctx) as record:
        record(nodes=2, edges=1)

    text = metrics.metrics_text()
    assert "memorization_graph_builder_stage_total" in text
    assert "memorization_graph_builder_stage_latency_ms" in text

    path = observability.persist_stage_artifact(ctx, "sample", {"a": 1})
    payload = json.loads(Path(path).read_text())
    assert payload == {"a": 1}
