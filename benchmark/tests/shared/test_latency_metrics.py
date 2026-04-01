from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Dict, List

from benchmark.shared.adapters.base import Query


def _benchmark_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if parent.name == "benchmark":
            return parent
    raise RuntimeError("benchmark root not found")


# benchmark/scripts is not a Python package; import the runner via path injection for tests.
sys.path.insert(0, str(_benchmark_root() / "scripts"))
from step5_run_benchmark import run_benchmark  # type: ignore  # noqa: E402


class _FakeAdapter:
    name = "fake"

    def answer(self, query: Query) -> Dict[str, Any]:
        return {
            "query_id": query.query_id,
            "answer": "ok",
            "evidence": ["e1"],
            "evidence_details": [{"event_id": "e1", "text": "t", "score": 0.1, "source": "event_search"}],
            "adapter": self.name,
            "debug": {
                "plan": {
                    "retrieval_latency_ms": 12.3,
                    "qa_latency_ms": 45.6,
                    "total_latency_ms": 60.0,
                }
            },
        }


def test_run_benchmark_collects_latency_breakdown():
    adapter = _FakeAdapter()
    queries: List[Dict[str, Any]] = [
        {
            "query_id": "q1",
            "text": "hello",
            "task": "L1",
            "ground_truth": "ok",
            "evidence_ids": ["e1"],
            "metadata": {"sample_id": "conv-26"},
        }
    ]

    out = run_benchmark(adapter, queries, judge=None, output_dir=None, verbose=False, concurrency=1)
    results = out["results"]
    assert len(results) == 1
    metrics = results[0]["metrics"]
    assert "latency_ms" in metrics
    assert metrics["retrieval_latency_ms"] == 12.3
    assert metrics["qa_latency_ms"] == 45.6
    assert metrics["adapter_total_latency_ms"] == 60.0
