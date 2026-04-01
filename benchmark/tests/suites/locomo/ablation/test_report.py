from __future__ import annotations

import json
from pathlib import Path

from benchmark.suites.locomo.ablation.matrix import default_ablation_specs
from benchmark.suites.locomo.ablation.report import build_summary_rows, render_markdown


def _write_aggregate(
    run_dir: Path,
    sample_id: str,
    *,
    accuracy: float,
    gold_hit_rate: float,
    retrieval_mean_ms: float = 120.0,
    per_api_ms: dict[str, tuple[int, float]] | None = None,
    by_task: dict[str, dict[str, int | float | None]] | None = None,
    partial: bool = False,
    query_failures: int = 0,
    qa_failures: int = 0,
    retrieval_failures: int = 0,
    run_errors: list[str] | None = None,
) -> None:
    sample_dir = run_dir / sample_id
    sample_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "sample_id": sample_id,
        "queries": 10,
        "completed_queries": 10,
        "judged": 10,
        "correct": int(accuracy * 10),
        "accuracy": accuracy,
        "gold_hit_rate": gold_hit_rate,
        "gold_hit_count": 10,
        "gold_hit_queries": 20,
        "query_failures": query_failures,
        "qa_failures": qa_failures,
        "retrieval_failures": retrieval_failures,
        "unexpected_failures": 0,
        "partial": partial,
        "run_errors": list(run_errors or []),
        "missing_query_ids": [],
        "by_task": dict(
            by_task
            or {
                "L1": {"count": 2, "correct": 2, "skipped": 0, "accuracy": 1.0},
                "L2": {"count": 2, "correct": 1, "skipped": 0, "accuracy": 0.5},
                "L3": {"count": 2, "correct": 2, "skipped": 0, "accuracy": 1.0},
                "L4": {"count": 2, "correct": 1, "skipped": 0, "accuracy": 0.5},
            }
        ),
        "official": {
            "overall_recall": 0.75,
            "overall_f1": 0.12,
        },
        "latency": {
            "retrieval_wall_ms": {
                "count": 10,
                "sum_ms": retrieval_mean_ms * 10.0,
                "mean_ms": retrieval_mean_ms,
            },
            "per_api_ms": {
                api: {
                    "count": count,
                    "sum_ms": sum_ms,
                    "mean_ms": (sum_ms / float(count) if count else None),
                }
                for api, (count, sum_ms) in dict(per_api_ms or {"search": (10, 600.0), "rerank": (10, 300.0)}).items()
            },
        },
    }
    (sample_dir / f"aggregate_{sample_id}.json").write_text(json.dumps(payload), encoding="utf-8")


def test_build_summary_rows_reads_all_specs(tmp_path: Path) -> None:
    specs = default_ablation_specs()
    sample_ids = ["conv-26", "conv-30"]
    for index, spec in enumerate(specs, start=1):
        for sample_id in sample_ids:
            _write_aggregate(tmp_path / spec.name, sample_id, accuracy=0.8 + index * 0.01, gold_hit_rate=0.6 + index * 0.01)

    rows = build_summary_rows(tmp_path, specs, sample_ids)
    assert len(rows) == 5
    assert rows[0]["experiment"] == "baseline_rerank_only"
    assert rows[-1]["experiment"] == "plain_semantic_rag"


def test_render_markdown_highlights_primary_metrics(tmp_path: Path) -> None:
    specs = default_ablation_specs()[:2]
    sample_ids = ["conv-26", "conv-30"]
    for spec in specs:
        for sample_id in sample_ids:
            _write_aggregate(tmp_path / spec.name, sample_id, accuracy=0.9, gold_hit_rate=0.7)

    rows = build_summary_rows(tmp_path, specs, sample_ids)
    markdown = render_markdown(rows, suite_dir=tmp_path)
    assert "Accuracy" in markdown
    assert "J-overall Binary" in markdown
    assert "Gold Hit@TopK" in markdown
    assert "Baseline" in markdown
    assert "Retrieval Mean" in markdown
    assert "Retrieval Latency Breakdown" in markdown


def test_build_summary_rows_surfaces_partial_failures(tmp_path: Path) -> None:
    specs = default_ablation_specs()[:1]
    sample_ids = ["conv-26", "conv-30"]
    _write_aggregate(
        tmp_path / specs[0].name,
        "conv-26",
        accuracy=0.9,
        gold_hit_rate=0.7,
        partial=True,
        query_failures=2,
        qa_failures=1,
        retrieval_failures=1,
        run_errors=["boom"],
    )
    _write_aggregate(tmp_path / specs[0].name, "conv-30", accuracy=0.8, gold_hit_rate=0.6)

    rows = build_summary_rows(tmp_path, specs, sample_ids)
    assert rows[0]["status"] == "partial"
    assert rows[0]["query_failures"] == 2
    assert rows[0]["qa_failures"] == 1
    assert rows[0]["retrieval_failures"] == 1
    assert rows[0]["run_errors_count"] == 1
    assert rows[0]["warnings_count"] >= 1


def test_build_summary_rows_aggregates_latency_breakdown(tmp_path: Path) -> None:
    specs = default_ablation_specs()[:1]
    sample_ids = ["conv-26", "conv-30"]
    _write_aggregate(
        tmp_path / specs[0].name,
        "conv-26",
        accuracy=0.9,
        gold_hit_rate=0.7,
        retrieval_mean_ms=100.0,
        per_api_ms={"search": (10, 700.0), "rerank": (10, 200.0)},
    )
    _write_aggregate(
        tmp_path / specs[0].name,
        "conv-30",
        accuracy=0.9,
        gold_hit_rate=0.7,
        retrieval_mean_ms=140.0,
        per_api_ms={"search": (10, 900.0), "rerank": (10, 400.0)},
    )

    rows = build_summary_rows(tmp_path, specs, sample_ids)
    assert rows[0]["retrieval_wall_mean_ms"] == 120.0
    assert "search:" in rows[0]["top_latency_apis"]
    assert "rerank:" in rows[0]["top_latency_apis"]


def test_build_summary_rows_recomputes_j_overall_binary_from_merged_tasks(tmp_path: Path) -> None:
    specs = default_ablation_specs()[:1]
    sample_ids = ["conv-26", "conv-30"]
    _write_aggregate(
        tmp_path / specs[0].name,
        "conv-26",
        accuracy=0.9,
        gold_hit_rate=0.7,
        by_task={
            "L1": {"count": 2, "correct": 2, "skipped": 0, "accuracy": 1.0},
            "L2": {"count": 2, "correct": 1, "skipped": 0, "accuracy": 0.5},
            "L3": {"count": 2, "correct": 1, "skipped": 0, "accuracy": 0.5},
            "L4": {"count": 2, "correct": 2, "skipped": 0, "accuracy": 1.0},
        },
    )
    _write_aggregate(
        tmp_path / specs[0].name,
        "conv-30",
        accuracy=0.9,
        gold_hit_rate=0.7,
        by_task={
            "L1": {"count": 2, "correct": 1, "skipped": 0, "accuracy": 0.5},
            "L2": {"count": 2, "correct": 2, "skipped": 0, "accuracy": 1.0},
            "L3": {"count": 2, "correct": 2, "skipped": 0, "accuracy": 1.0},
            "L4": {"count": 2, "correct": 1, "skipped": 0, "accuracy": 0.5},
        },
    )

    rows = build_summary_rows(tmp_path, specs, sample_ids)
    assert rows[0]["j_overall_binary"] == 0.75
