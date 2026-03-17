from __future__ import annotations

import json
from pathlib import Path

from benchmark.shared.adapters.local_adapter import LocalAdapter
from benchmark.scripts.runner import run_benchmark


def test_sample_pipeline(tmp_path: Path) -> None:
    dataset = Path("benchmark/sample_data/events_sample.jsonl")
    queries = Path("benchmark/sample_data/queries_sample.jsonl")
    adapter = LocalAdapter()

    result = run_benchmark(adapter, dataset, queries)

    assert result["adapter"] == "local"
    assert result["aggregate"]["exact_match"] == 1.0
    assert result["aggregate"].get("support_recall", 0.0) == 1.0

    output = tmp_path / "result.json"
    output.write_text(json.dumps(result))
    assert output.exists()


def test_judge_uses_expected_answer_as_ground_truth(tmp_path: Path) -> None:
    dataset_path = tmp_path / "events.jsonl"
    dataset_path.write_text(json.dumps({"event_id": "e1", "text": "foo"}) + "\n")

    queries_path = tmp_path / "queries.jsonl"
    queries_path.write_text(
        json.dumps(
            {
                "id": "q1",
                "text": "foo",
                "metadata": {"expected_answer": "foo"},
            }
        )
        + "\n"
    )

    class DummyJudge:
        def __init__(self) -> None:
            self.seen_ground_truth: list[str | None] = []

        def evaluate(self, query: str, answer: str, evidence: list[str], task: str, ground_truth: str | None = None):
            self.seen_ground_truth.append(ground_truth)

            class _Score:
                def to_dict(self) -> dict[str, float]:
                    return {"j_overall": 1.0}

            return _Score()

    adapter = LocalAdapter()
    judge = DummyJudge()

    result = run_benchmark(adapter, dataset_path, queries_path, judge=judge)

    assert judge.seen_ground_truth == ["foo"]
    assert result["j_score_aggregate"].get("j_overall_mean") == 1.0
