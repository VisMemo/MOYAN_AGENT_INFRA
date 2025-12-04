from __future__ import annotations

import json
from pathlib import Path

from benchmark.adapters.local_adapter import LocalAdapter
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
