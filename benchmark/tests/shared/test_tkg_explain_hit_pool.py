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


class _ExplainOnlyAdapter:
    name = "explain_only"

    def answer(self, query: Query) -> Dict[str, Any]:
        # Simulate a case where top-level evidence IDs do not directly match gold evidence,
        # but tkg_explain.utterances carries the matched ID.
        return {
            "query_id": query.query_id,
            "answer": "ok",
            "evidence": ["sim-hit-001"],
            "evidence_details": [
                {
                    "event_id": "sim-hit-001",
                    "source": "event_search",
                    "tkg_explain": {
                        "utterances": [
                            {"id": "conv-26_D1_3"},
                        ]
                    },
                }
            ],
            "adapter": self.name,
            "debug": {"plan": {"retrieval_latency_ms": 10.0, "qa_latency_ms": 20.0, "total_latency_ms": 35.0}},
        }


def test_tkg_explain_utterance_ids_are_counted_in_hit_pool() -> None:
    adapter = _ExplainOnlyAdapter()
    queries: List[Dict[str, Any]] = [
        {
            "query_id": "q1",
            "text": "When did Caroline go to the LGBTQ support group?",
            "task": "L2",
            "ground_truth": "7 May 2023",
            "evidence_ids": ["conv-26_D1_3"],
            "metadata": {"sample_id": "conv-26"},
        }
    ]

    out = run_benchmark(adapter, queries, judge=None, output_dir=None, verbose=False, concurrency=1)

    # audit_retrieval hit pool should include tkg_explain.utterances[*].id
    assert out["audit_summary"]["evidence_hit_total"] == 1
    assert out["audit_summary"]["evidence_expected_total"] == 1

    # compute_metrics support_recall should also use the same expanded hit pool
    metrics = out["results"][0]["metrics"]
    assert metrics.get("support_recall") == 1.0
