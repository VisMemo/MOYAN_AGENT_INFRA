from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any, Dict, List

from benchmark.suites.locomo.ablation.matrix import AblationSpec


def _safe_float(value: Any) -> float | None:
    if value is None:
        return None
    try:
        return float(value)
    except Exception:
        return None


def _format_pct(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value * 100.0:.2f}%"


def _safe_int(value: Any) -> int | None:
    if value is None:
        return None
    try:
        return int(value)
    except Exception:
        return None


def _safe_dict(value: Any) -> Dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _stats_count_and_sum_ms(stats: Dict[str, Any]) -> tuple[int, float]:
    count = int(_safe_int(stats.get("count")) or 0)
    sum_ms = _safe_float(stats.get("sum_ms"))
    if sum_ms is None and count > 0:
        mean_ms = _safe_float(stats.get("mean_ms"))
        if mean_ms is not None:
            sum_ms = mean_ms * float(count)
    return count, float(sum_ms or 0.0)


def _format_ms(value: float | None) -> str:
    if value is None:
        return "n/a"
    return f"{value:.1f}ms"


def _format_top_latency_apis(entries: List[Dict[str, Any]], *, limit: int = 5) -> str:
    parts: List[str] = []
    for item in entries[:limit]:
        share = _safe_float(item.get("share_of_tracked_api"))
        share_text = (f"{share * 100.0:.1f}%" if share is not None else "n/a")
        parts.append(
            "{api}:{ms_per_query} {share}".format(
                api=str(item.get("api") or ""),
                ms_per_query=_format_ms(_safe_float(item.get("mean_ms_per_query"))),
                share=share_text,
            )
        )
    return " | ".join(parts)


def load_sample_aggregate(run_dir: Path, sample_id: str) -> Dict[str, Any]:
    aggregate_path = run_dir / sample_id / f"aggregate_{sample_id}.json"
    if not aggregate_path.exists():
        raise FileNotFoundError(f"aggregate for sample_id={sample_id} not found under {run_dir}")
    return json.loads(aggregate_path.read_text(encoding="utf-8"))


def _collect_warnings(aggregate: Dict[str, Any], *, sample_id: str) -> List[str]:
    warnings: List[str] = []
    if bool(aggregate.get("partial")):
        warnings.append(f"{sample_id}:partial")
    for key in ("queries", "completed_queries", "judged", "correct"):
        if _safe_int(aggregate.get(key)) is None:
            warnings.append(f"{sample_id}:missing_{key}")
    if _safe_int(aggregate.get("query_failures")) not in (None, 0):
        warnings.append(f"{sample_id}:query_failures={int(aggregate.get('query_failures') or 0)}")
    if _safe_int(aggregate.get("qa_failures")) not in (None, 0):
        warnings.append(f"{sample_id}:qa_failures={int(aggregate.get('qa_failures') or 0)}")
    if _safe_int(aggregate.get("retrieval_failures")) not in (None, 0):
        warnings.append(f"{sample_id}:retrieval_failures={int(aggregate.get('retrieval_failures') or 0)}")
    if _safe_int(aggregate.get("unexpected_failures")) not in (None, 0):
        warnings.append(f"{sample_id}:unexpected_failures={int(aggregate.get('unexpected_failures') or 0)}")
    missing_query_ids = list(aggregate.get("missing_query_ids") or [])
    if missing_query_ids:
        warnings.append(f"{sample_id}:missing_query_ids={len(missing_query_ids)}")
    run_errors = list(aggregate.get("run_errors") or [])
    if run_errors:
        warnings.append(f"{sample_id}:run_errors={len(run_errors)}")
    return warnings


def _status_for_row(*, partial: bool, query_failures: int, run_errors_count: int, warnings_count: int) -> str:
    if partial or query_failures > 0 or run_errors_count > 0:
        return "partial"
    if warnings_count > 0:
        return "warning"
    return "ok"


def _merge_by_task(sample_aggregates: List[Dict[str, Any]]) -> Dict[str, Dict[str, int]]:
    merged: Dict[str, Dict[str, int]] = {}
    for aggregate in sample_aggregates:
        by_task = aggregate.get("by_task") if isinstance(aggregate.get("by_task"), dict) else {}
        for task, raw_bucket in by_task.items():
            bucket = raw_bucket if isinstance(raw_bucket, dict) else {}
            dst = merged.setdefault(str(task), {"count": 0, "correct": 0, "skipped": 0})
            dst["count"] += int(bucket.get("count") or 0)
            dst["correct"] += int(bucket.get("correct") or 0)
            dst["skipped"] += int(bucket.get("skipped") or 0)
    for bucket in merged.values():
        count = int(bucket.get("count") or 0)
        correct = int(bucket.get("correct") or 0)
        bucket["accuracy"] = (correct / count) if count else None
    return merged


def _compute_j_overall_binary(by_task: Dict[str, Any]) -> float | None:
    def _acc(task: str) -> float:
        bucket = by_task.get(task) if isinstance(by_task, dict) else None
        if not isinstance(bucket, dict):
            return 0.0
        value = bucket.get("accuracy")
        try:
            return float(value) if value is not None else 0.0
        except Exception:
            return 0.0

    present_core_acc: List[float] = []
    for task in ("L1", "L2", "L3", "L4"):
        bucket = by_task.get(task) if isinstance(by_task, dict) else None
        count = int((bucket or {}).get("count") or 0) if isinstance(bucket, dict) else 0
        if count > 0:
            present_core_acc.append(_acc(task))
    if not present_core_acc:
        return None
    return sum(present_core_acc) / float(len(present_core_acc))


def build_summary_rows(suite_dir: Path, specs: List[AblationSpec], sample_ids: List[str]) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    for spec in specs:
        run_dir = suite_dir / spec.name
        sample_aggregates = [load_sample_aggregate(run_dir, sample_id) for sample_id in sample_ids]
        merged_by_task = _merge_by_task(sample_aggregates)
        judged = sum(int(item.get("judged") or 0) for item in sample_aggregates)
        correct = sum(int(item.get("correct") or 0) for item in sample_aggregates)
        gold_hit_count = sum(int(item.get("gold_hit_count") or 0) for item in sample_aggregates)
        gold_hit_queries = sum(int(item.get("gold_hit_queries") or 0) for item in sample_aggregates)
        weighted_queries = sum(int(item.get("completed_queries") or item.get("queries") or 0) for item in sample_aggregates)
        queries = sum(int(item.get("queries") or 0) for item in sample_aggregates)
        completed_queries = sum(int(item.get("completed_queries") or 0) for item in sample_aggregates)
        recall_weighted_sum = 0.0
        f1_weighted_sum = 0.0
        retrieval_wall_count = 0
        retrieval_wall_sum_ms = 0.0
        per_api_rollup: Dict[str, Dict[str, float]] = {}
        query_failures = 0
        qa_failures = 0
        retrieval_failures = 0
        unexpected_failures = 0
        run_errors_count = 0
        missing_query_ids_count = 0
        partial = False
        warnings: List[str] = []
        for aggregate in sample_aggregates:
            official = aggregate.get("official") if isinstance(aggregate.get("official"), dict) else {}
            weight = int(aggregate.get("completed_queries") or aggregate.get("queries") or 0)
            recall_value = _safe_float(official.get("overall_recall"))
            f1_value = _safe_float(official.get("overall_f1"))
            if recall_value is not None:
                recall_weighted_sum += recall_value * float(weight)
            if f1_value is not None:
                f1_weighted_sum += f1_value * float(weight)
            latency = _safe_dict(aggregate.get("latency"))
            retrieval_wall_stats = _safe_dict(latency.get("retrieval_wall_ms"))
            wall_count, wall_sum_ms = _stats_count_and_sum_ms(retrieval_wall_stats)
            retrieval_wall_count += wall_count
            retrieval_wall_sum_ms += wall_sum_ms
            per_api_ms = _safe_dict(latency.get("per_api_ms"))
            for api_name, raw_stats in per_api_ms.items():
                stats = _safe_dict(raw_stats)
                api_count, api_sum_ms = _stats_count_and_sum_ms(stats)
                bucket = per_api_rollup.setdefault(str(api_name), {"count": 0.0, "sum_ms": 0.0})
                bucket["count"] += float(api_count)
                bucket["sum_ms"] += float(api_sum_ms)
            query_failures += int(aggregate.get("query_failures") or 0)
            qa_failures += int(aggregate.get("qa_failures") or 0)
            retrieval_failures += int(aggregate.get("retrieval_failures") or 0)
            unexpected_failures += int(aggregate.get("unexpected_failures") or 0)
            run_errors_count += len(list(aggregate.get("run_errors") or []))
            missing_query_ids_count += len(list(aggregate.get("missing_query_ids") or []))
            partial = partial or bool(aggregate.get("partial"))
            warnings.extend(_collect_warnings(aggregate, sample_id=str(aggregate.get("sample_id") or "")))
        status = _status_for_row(
            partial=partial,
            query_failures=query_failures,
            run_errors_count=run_errors_count,
            warnings_count=len(warnings),
        )
        tracked_api_sum_ms = sum(float(bucket.get("sum_ms") or 0.0) for bucket in per_api_rollup.values())
        top_latency_entries: List[Dict[str, Any]] = []
        for api_name, bucket in sorted(per_api_rollup.items(), key=lambda item: float(item[1].get("sum_ms") or 0.0), reverse=True):
            api_sum_ms = float(bucket.get("sum_ms") or 0.0)
            api_count = int(bucket.get("count") or 0.0)
            top_latency_entries.append(
                {
                    "api": api_name,
                    "count": api_count,
                    "sum_ms": api_sum_ms,
                    "mean_ms_per_query": (api_sum_ms / float(retrieval_wall_count) if retrieval_wall_count else None),
                    "mean_ms_per_call": (api_sum_ms / float(api_count) if api_count else None),
                    "share_of_tracked_api": (api_sum_ms / float(tracked_api_sum_ms) if tracked_api_sum_ms else None),
                }
            )
        row = {
            "experiment": spec.name,
            "title": spec.title,
            "status": status,
            "accuracy": (correct / judged if judged else None),
            "j_overall_binary": _compute_j_overall_binary(merged_by_task),
            "gold_hit_rate": (gold_hit_count / gold_hit_queries if gold_hit_queries else None),
            "gold_hit_count": gold_hit_count,
            "gold_hit_queries": gold_hit_queries,
            "official_overall_recall": (recall_weighted_sum / float(weighted_queries) if weighted_queries else None),
            "official_overall_f1": (f1_weighted_sum / float(weighted_queries) if weighted_queries else None),
            "queries": queries,
            "completed_queries": completed_queries,
            "retrieval_wall_mean_ms": (retrieval_wall_sum_ms / float(retrieval_wall_count) if retrieval_wall_count else None),
            "tracked_api_latency_sum_ms": tracked_api_sum_ms,
            "top_latency_apis": _format_top_latency_apis(top_latency_entries),
            "query_failures": query_failures,
            "qa_failures": qa_failures,
            "retrieval_failures": retrieval_failures,
            "unexpected_failures": unexpected_failures,
            "run_errors_count": run_errors_count,
            "missing_query_ids_count": missing_query_ids_count,
            "warnings_count": len(warnings),
            "warnings": " | ".join(warnings[:20]),
            "partial": partial,
            "sample_ids": ",".join(sample_ids),
            "run_dir": str(run_dir),
        }
        rows.append(row)
    return rows


def render_markdown(rows: List[Dict[str, Any]], *, suite_dir: Path) -> str:
    lines: List[str] = []
    lines.append("# LoCoMo Ablation Summary")
    lines.append("")
    lines.append(f"- suite_dir: `{suite_dir}`")
    sample_ids = rows[0].get("sample_ids") if rows else ""
    lines.append(f"- sample_ids: `{sample_ids}`")
    lines.append("- primary_metrics: `accuracy`, `j_overall_binary`, `gold_hit_at_topk`")
    lines.append("- secondary_metrics: `official_overall_recall`, `official_overall_f1`, `retrieval_wall_mean_ms`")
    if any((row.get("status") or "") != "ok" for row in rows):
        lines.append("- attention: at least one experiment is partial or has explicit failure signals")
    lines.append("")
    lines.append("| Experiment | Status | Accuracy | J-overall Binary | Gold Hit@TopK | Official Recall | Official F1 | Retrieval Mean | Queries | Completed | Query Failures | QA Failures | Retrieval Failures | Run Errors | Partial |")
    lines.append("| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for row in rows:
        lines.append(
            "| {title} | {status} | {accuracy} | {j_overall_binary} | {gold_hit_rate} | {official_overall_recall} | {official_overall_f1} | {retrieval_wall_mean_ms} | {queries} | {completed_queries} | {query_failures} | {qa_failures} | {retrieval_failures} | {run_errors_count} | {partial} |".format(
                title=row["title"],
                status=row.get("status"),
                accuracy=_format_pct(row.get("accuracy")),
                j_overall_binary=(
                    f"{float(row['j_overall_binary']):.4f}" if row.get("j_overall_binary") is not None else "n/a"
                ),
                gold_hit_rate=_format_pct(row.get("gold_hit_rate")),
                official_overall_recall=_format_pct(row.get("official_overall_recall")),
                official_overall_f1=(
                    f"{row['official_overall_f1']:.4f}" if row.get("official_overall_f1") is not None else "n/a"
                ),
                retrieval_wall_mean_ms=_format_ms(_safe_float(row.get("retrieval_wall_mean_ms"))),
                queries=row.get("queries"),
                completed_queries=row.get("completed_queries"),
                query_failures=row.get("query_failures"),
                qa_failures=row.get("qa_failures"),
                retrieval_failures=row.get("retrieval_failures"),
                run_errors_count=row.get("run_errors_count"),
                partial=str(bool(row.get("partial"))).lower(),
            )
        )
    warning_rows = [row for row in rows if int(row.get("warnings_count") or 0) > 0]
    if warning_rows:
        lines.append("")
        lines.append("## Warnings")
        for row in warning_rows:
            lines.append(f"- `{row['experiment']}`: {row.get('warnings')}")
    latency_rows = [row for row in rows if str(row.get("top_latency_apis") or "").strip()]
    if latency_rows:
        lines.append("")
        lines.append("## Retrieval Latency Breakdown")
        for row in latency_rows:
            lines.append(
                "- `{experiment}`: retrieval_mean={retrieval_mean}; top_apis={top_apis}".format(
                    experiment=row["experiment"],
                    retrieval_mean=_format_ms(_safe_float(row.get("retrieval_wall_mean_ms"))),
                    top_apis=row.get("top_latency_apis"),
                )
            )
    lines.append("")
    lines.append("## Run Directories")
    for row in rows:
        lines.append(f"- `{row['experiment']}` -> `{row['run_dir']}`")
    lines.append("")
    return "\n".join(lines)


def write_summary_files(suite_dir: Path, rows: List[Dict[str, Any]]) -> Dict[str, Path]:
    csv_path = suite_dir / "ablation_summary.csv"
    md_path = suite_dir / "ablation_summary.md"
    fieldnames = [
        "experiment",
        "title",
        "accuracy",
        "j_overall_binary",
        "gold_hit_rate",
        "gold_hit_count",
        "gold_hit_queries",
        "official_overall_recall",
        "official_overall_f1",
        "status",
        "queries",
        "completed_queries",
        "retrieval_wall_mean_ms",
        "tracked_api_latency_sum_ms",
        "top_latency_apis",
        "query_failures",
        "qa_failures",
        "retrieval_failures",
        "unexpected_failures",
        "run_errors_count",
        "missing_query_ids_count",
        "warnings_count",
        "warnings",
        "partial",
        "sample_ids",
        "run_dir",
    ]
    with csv_path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        for row in rows:
            writer.writerow(row)
    md_path.write_text(render_markdown(rows, suite_dir=suite_dir), encoding="utf-8")
    return {"csv": csv_path, "markdown": md_path}
