#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import hmac
import hashlib
import importlib.util
import json
import os
import re
import sys
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
load_dotenv(_ROOT / ".env")

import httpx

from benchmark.suites.locomo.dataset import (
    LocomoQuestion,
    build_turns_for_session_write,
    discover_sample_ids,
    event_ids_to_dia_ids,
    load_locomo_sample,
    sample_to_questions,
)
from benchmark.suites.locomo.official_metrics import aggregate_rows, compute_context_recall, score_prediction
from benchmark.suites.locomo.official_protocol import build_official_prompt, canonical_prompt_style, postprocess_prediction
from modules.memory.application.config import get_llm_selection, load_memory_config
from modules.memory.application.llm_adapter import build_llm_from_byok, build_llm_from_config, build_llm_from_env


def _format_error(exc: BaseException) -> str:
    return f"{type(exc).__name__}: {str(exc)[:240]}"


def _should_retry_qa_exception(exc: BaseException) -> bool:
    if isinstance(exc, (httpx.ReadTimeout, httpx.ReadError, httpx.ConnectError, httpx.RemoteProtocolError)):
        return True
    if isinstance(exc, httpx.HTTPStatusError):
        try:
            code = int(exc.response.status_code)
        except Exception:
            code = 0
        return code in {408, 409, 425, 429, 500, 502, 503, 504}
    name = type(exc).__name__.lower()
    return any(
        marker in name
        for marker in (
            "ratelimit",
            "timeout",
            "connection",
            "serviceunavailable",
            "internalserver",
            "apiconnection",
            "apierror",
        )
    )


def _pct(values: List[float], p: float) -> Optional[float]:
    if not values:
        return None
    xs = sorted(float(x) for x in values)
    if p <= 0:
        return xs[0]
    if p >= 100:
        return xs[-1]
    k = (len(xs) - 1) * (p / 100.0)
    f = int(k)
    c = min(f + 1, len(xs) - 1)
    if f == c:
        return xs[f]
    d0 = xs[f] * (c - k)
    d1 = xs[c] * (k - f)
    return d0 + d1


def _latency_stats(values: List[float]) -> Dict[str, Any]:
    if not values:
        return {"count": 0}
    xs = [float(x) for x in values]
    return {
        "count": len(xs),
        "sum_ms": float(sum(xs)),
        "min_ms": min(xs),
        "max_ms": max(xs),
        "mean_ms": sum(xs) / len(xs),
        "p50_ms": _pct(xs, 50),
        "p90_ms": _pct(xs, 90),
        "p95_ms": _pct(xs, 95),
        "p99_ms": _pct(xs, 99),
    }


def _scalar_stats(values: List[float]) -> Dict[str, Any]:
    if not values:
        return {"count": 0}
    xs = [float(x) for x in values]
    return {
        "count": len(xs),
        "sum": float(sum(xs)),
        "min": min(xs),
        "max": max(xs),
        "mean": sum(xs) / len(xs),
        "p50": _pct(xs, 50),
        "p90": _pct(xs, 90),
        "p95": _pct(xs, 95),
        "p99": _pct(xs, 99),
    }


def _resolve_sample_ids(raw_input: Path, raw_sample_id: str) -> List[str]:
    if raw_sample_id == "0":
        return discover_sample_ids(raw_input)
    return [raw_sample_id]


def _sample_scope_label(sample_ids: List[str]) -> str:
    if len(sample_ids) == 1:
        raw = str(sample_ids[0]).strip()
    elif sample_ids:
        raw = "all"
    else:
        raw = "sample"
    label = re.sub(r"[^a-zA-Z0-9]+", "", raw).lower()
    return label or "sample"


def _is_auto_value(value: object) -> bool:
    raw = str(value or "").strip().lower()
    return raw in {"", "auto"}


def _apply_default_isolation(args: argparse.Namespace, sample_ids: List[str]) -> None:
    scope = _sample_scope_label(sample_ids)
    day = datetime.now().strftime("%Y%m%d")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    token = hashlib.sha1(f"{time.time_ns()}:{os.getpid()}:{scope}".encode("utf-8")).hexdigest()[:6]
    if _is_auto_value(getattr(args, "tenant", "")):
        args.tenant = f"locomo_bench_{day}_{scope}_{token}"
        print(f"ℹ️ Auto-generated tenant: {args.tenant}", flush=True)
    if _is_auto_value(getattr(args, "commit_id", "")):
        args.commit_id = f"locomo_commit_{stamp}_{scope}_{token}"
        print(f"ℹ️ Auto-generated commit_id: {args.commit_id}", flush=True)


def _sign_request(*, secret: str, ts: int, path: str, body: bytes) -> str:
    payload = f"{ts}.{path}".encode() + b"." + body
    return hmac.new(str(secret).encode(), payload, hashlib.sha256).hexdigest()


def _build_client_meta(args: argparse.Namespace, *, user_id: str) -> Dict[str, Any]:
    meta: Dict[str, Any] = {
        "memory_policy": str(args.memory_policy),
        "user_id": str(user_id),
    }
    mode = str(args.llm_mode or "platform").strip().lower()
    if mode == "byok":
        meta.update(
            {
                "llm_mode": "byok",
                "llm_provider": str(args.byok_provider or ""),
                "llm_model": str(args.byok_model or ""),
                "llm_api_key": str(args.byok_api_key or ""),
            }
        )
        if args.byok_base_url:
            meta["llm_base_url"] = str(args.byok_base_url)
    else:
        meta["llm_mode"] = "platform"
    if args.stage2_enabled is not None:
        meta["stage2_enabled"] = bool(args.stage2_enabled)
    if args.stage3_extract is not None:
        meta["stage3_extract"] = bool(args.stage3_extract)
    if getattr(args, "overwrite_existing", False):
        meta["overwrite_existing"] = True
    return meta


def _usage_value(payload: Dict[str, Any], *path: str) -> Optional[float]:
    cur: Any = payload
    for key in path:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(key)
    if cur is None:
        return None
    try:
        return float(cur)
    except Exception:
        return None


def _llm_usage_to_dict(usage: Any) -> Optional[Dict[str, Any]]:
    if usage is None:
        return None
    return {
        "provider": str(getattr(usage, "provider", "") or ""),
        "model": str(getattr(usage, "model", "") or ""),
        "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
        "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
        "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
        "cost_usd": getattr(usage, "cost_usd", None),
    }


def _collect_failure_examples(rows: List[Dict[str, Any]], *, limit: int = 20) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        if not any(row.get(key) for key in ("retrieval_error", "qa_error", "unexpected_error", "j_score_error")):
            continue
        item: Dict[str, Any] = {"query_id": row.get("query_id")}
        for key in ("retrieval_error", "qa_error", "unexpected_error", "j_score_error"):
            if row.get(key):
                item[key] = row.get(key)
        out.append(item)
        if len(out) >= limit:
            break
    return out


def _compute_gold_hit(gold_evidence: List[str], retrieved_context_ids: List[str]) -> Optional[bool]:
    gold = {str(item).strip() for item in list(gold_evidence or []) if str(item).strip()}
    if not gold:
        return None
    retrieved = {str(item).strip() for item in list(retrieved_context_ids or []) if str(item).strip()}
    return bool(gold & retrieved)


def _build_aggregate_payload(
    *,
    args: argparse.Namespace,
    session_id: str,
    qa_model_info: str,
    judge_model_info: str,
    questions: List[LocomoQuestion],
    rows: List[Dict[str, Any]],
    official: Dict[str, Any],
    by_task: Dict[str, Any],
    judge_enabled: bool,
    judge_error: Optional[str],
    j_overall_binary: Optional[float],
    per_category_accuracy: Dict[str, float],
    judged: int,
    correct: int,
    write_latency_ms: float,
    retrieval_wall_ms: List[float],
    qa_stage_ms: List[float],
    total_stage_ms: List[float],
    per_api_ms: Dict[str, List[float]],
    retrieval_prompt_tokens: List[float],
    retrieval_completion_tokens: List[float],
    retrieval_total_cost: List[float],
    qa_prompt_tokens: List[float],
    qa_completion_tokens: List[float],
    dialog_v2_test_ablation: Optional[Dict[str, Any]],
    run_errors: List[str],
) -> Dict[str, Any]:
    retrieval_failures = sum(1 for row in rows if row.get("retrieval_error"))
    qa_failures = sum(1 for row in rows if row.get("qa_error"))
    unexpected_failures = sum(1 for row in rows if row.get("unexpected_error"))
    gold_hit_values = [row.get("gold_hit") for row in rows if row.get("gold_hit") is not None]
    gold_hit_queries = len(gold_hit_values)
    gold_hit_count = sum(1 for value in gold_hit_values if bool(value))
    completed_queries = len(rows)
    expected_query_ids = [question.query_id for question in questions]
    seen_query_ids = {str(row.get("query_id") or "") for row in rows if str(row.get("query_id") or "")}
    missing_query_ids = [query_id for query_id in expected_query_ids if query_id not in seen_query_ids]
    raw_disabled_routes = (
        (dialog_v2_test_ablation or {}).get("disabled_routes")
        if isinstance(dialog_v2_test_ablation, dict)
        else ""
    )
    if isinstance(raw_disabled_routes, (list, tuple, set, frozenset)):
        disabled_routes = {
            str(item or "").strip().lower()
            for item in raw_disabled_routes
            if str(item or "").strip()
        }
    else:
        disabled_routes = set(_split_csv_items(raw_disabled_routes))
    route_toggles = {
        "event": not bool(getattr(args, "disable_event_route", False)),
        "evidence": not bool(getattr(args, "disable_evidence_route", False)),
        "knowledge": not bool(getattr(args, "disable_knowledge_route", False)),
        "entity": not bool(getattr(args, "disable_entity_route", False)),
        "time": not bool(getattr(args, "disable_time_route", False)),
    }
    for route_name in disabled_routes:
        if route_name in route_toggles:
            route_toggles[route_name] = False
    return {
        "sample_id": session_id,
        "meta": {
            "timestamp": datetime.now().isoformat(),
            "run_tag": str(args.run_tag or ""),
            "qa_mode": ("server" if bool(args.use_server_answer) else f"{canonical_prompt_style(str(args.qa_prompt_style))}_local"),
            "qa_model": qa_model_info,
            "judge_model": judge_model_info,
            "tenant_id": str(args.tenant),
            "commit_id": str(args.commit_id or ""),
            "retrieval_strategy": str(getattr(args, "strategy", "dialog_v2")),
            "topk": (int(args.topk) if getattr(args, "topk", None) is not None else None),
            "route_toggles": route_toggles,
            **(
                {"dialog_v2_test_ablation": dict(dialog_v2_test_ablation)}
                if isinstance(dialog_v2_test_ablation, dict)
                else {}
            ),
        },
        "queries": len(questions),
        "completed_queries": completed_queries,
        "partial": bool(run_errors or missing_query_ids or completed_queries < len(questions)),
        "missing_query_ids": missing_query_ids,
        "run_errors": list(run_errors),
        "failure_examples": _collect_failure_examples(rows),
        "official": official,
        "judge_enabled": bool(judge_enabled),
        "judge_error": judge_error,
        "retrieval_failures": retrieval_failures,
        "qa_failures": qa_failures,
        "unexpected_failures": unexpected_failures,
        "query_failures": retrieval_failures + qa_failures + unexpected_failures,
        "gold_hit_queries": gold_hit_queries,
        "gold_hit_count": gold_hit_count,
        "gold_hit_rate": (gold_hit_count / gold_hit_queries if gold_hit_queries else None),
        "judged": judged,
        "correct": correct,
        "accuracy": (correct / judged if judged else None),
        "by_task": by_task,
        "per_category_accuracy": per_category_accuracy,
        "j_overall_binary": j_overall_binary,
        "latency": {
            "write_total_ms": _latency_stats([write_latency_ms] if write_latency_ms else []),
            "retrieval_wall_ms": _latency_stats(retrieval_wall_ms),
            "qa_stage_ms": _latency_stats(qa_stage_ms),
            "total_stage_ms": _latency_stats(total_stage_ms),
            "per_api_ms": {name: _latency_stats(values) for name, values in sorted(per_api_ms.items())},
        },
        "usage": {
            "retrieval_prompt_tokens": _scalar_stats(retrieval_prompt_tokens),
            "retrieval_completion_tokens": _scalar_stats(retrieval_completion_tokens),
            "retrieval_total_cost_usd": _scalar_stats(retrieval_total_cost),
            "qa_prompt_tokens": _scalar_stats(qa_prompt_tokens),
            "qa_completion_tokens": _scalar_stats(qa_completion_tokens),
        },
    }


def _get_next_seq(root: Path) -> int:
    max_seq = 0
    if not root.exists():
        return 1
    for child in root.iterdir():
        if child.is_dir() and child.name.startswith("run_"):
            match = re.match(r"^run_(\d+)_", child.name)
            if not match:
                continue
            try:
                max_seq = max(max_seq, int(match.group(1)))
            except ValueError:
                continue
    return max_seq + 1


def _render_report_md(aggregate: Dict[str, Any]) -> str:
    official = aggregate.get("official") if isinstance(aggregate.get("official"), dict) else {}
    meta = aggregate.get("meta") if isinstance(aggregate.get("meta"), dict) else {}
    lines: List[str] = []
    lines.append(f"# LoCoMo Official-Aligned E2E Report: {aggregate.get('sample_id')}")
    lines.append("")
    lines.append("## Summary")
    lines.append(f"- sample_id: `{aggregate.get('sample_id')}`")
    lines.append(f"- queries: `{aggregate.get('queries')}`")
    lines.append(f"- completed_queries: `{aggregate.get('completed_queries')}`")
    lines.append(f"- partial: `{aggregate.get('partial')}`")
    if official.get("overall_f1") is not None:
        lines.append(f"- official_overall_f1: `{float(official.get('overall_f1')):.4f}`")
    if official.get("overall_recall") is not None:
        lines.append(f"- official_overall_recall: `{float(official.get('overall_recall')):.4f}`")
    if aggregate.get("gold_hit_rate") is not None:
        lines.append(
            f"- gold_hit_at_topk: `{float(aggregate.get('gold_hit_rate')):.4f}` "
            f"({aggregate.get('gold_hit_count')}/{aggregate.get('gold_hit_queries')})"
        )
    lines.append(f"- judge_enabled: `{aggregate.get('judge_enabled')}`")
    lines.append(f"- retrieval_failures: `{aggregate.get('retrieval_failures')}`")
    lines.append(f"- qa_failures: `{aggregate.get('qa_failures')}`")
    lines.append(f"- unexpected_failures: `{aggregate.get('unexpected_failures')}`")
    if aggregate.get("query_failures") is not None:
        lines.append(f"- query_failures: `{aggregate.get('query_failures')}`")
    if aggregate.get("accuracy") is not None:
        lines.append(f"- judge_accuracy: `{float(aggregate.get('accuracy')):.4f}`")
    if aggregate.get("j_overall_binary") is not None:
        lines.append(f"- j_overall_binary (exclude L5): `{float(aggregate.get('j_overall_binary')):.4f}`")
    if aggregate.get("run_errors"):
        lines.append("- run_errors:")
        for err in list(aggregate.get("run_errors") or [])[:10]:
            lines.append(f"  - `{err}`")
    lines.append("")
    lines.append("## Retrieval Setup")
    lines.append(f"- strategy: `{meta.get('retrieval_strategy')}`")
    lines.append(f"- topk: `{meta.get('topk')}`")
    route_toggles = meta.get("route_toggles") if isinstance(meta.get("route_toggles"), dict) else {}
    if route_toggles:
        lines.append("- route_toggles: " + ", ".join(f"{key}={value}" for key, value in sorted(route_toggles.items())))
    test_ablation = meta.get("dialog_v2_test_ablation") if isinstance(meta.get("dialog_v2_test_ablation"), dict) else {}
    if test_ablation:
        lines.append("- dialog_v2_test_ablation: `" + json.dumps(test_ablation, ensure_ascii=False, sort_keys=True) + "`")
    lines.append("")
    if aggregate.get("missing_query_ids"):
        lines.append("## Missing Queries")
        missing = list(aggregate.get("missing_query_ids") or [])
        preview = missing[:30]
        for query_id in preview:
            lines.append(f"- `{query_id}`")
        if len(missing) > len(preview):
            lines.append(f"- ... and {len(missing) - len(preview)} more")
        lines.append("")
    if aggregate.get("failure_examples"):
        lines.append("## Failure Examples")
        for item in list(aggregate.get("failure_examples") or [])[:20]:
            if not isinstance(item, dict):
                continue
            query_id = item.get("query_id")
            parts = [f"`{query_id}`"] if query_id else []
            for key in ("retrieval_error", "qa_error", "unexpected_error", "j_score_error"):
                value = item.get(key)
                if value:
                    parts.append(f"{key}={value}")
            lines.append(f"- {'; '.join(parts)}")
        lines.append("")
    lines.append("## Official F1 By Category")
    for category, item in (official.get("by_category") or {}).items():
        label = item.get("label")
        count = item.get("count")
        score = item.get("f1")
        recall = item.get("recall")
        score_str = f"{float(score):.4f}" if score is not None else "n/a"
        recall_str = f"{float(recall):.4f}" if recall is not None else "n/a"
        lines.append(f"- category {category} ({label}): count={count} f1={score_str} recall={recall_str}")
    lines.append("")
    lines.append("## Judge Accuracy By Task")
    for task, bucket in (aggregate.get("by_task") or {}).items():
        if not isinstance(bucket, dict):
            continue
        acc = bucket.get("accuracy")
        acc_str = f"{float(acc):.4f}" if acc is not None else "n/a"
        lines.append(f"- {task}: {bucket.get('correct')}/{bucket.get('count')} ({acc_str})")
    lines.append("")
    lines.append("## Latency (ms)")
    for name, stats in (aggregate.get("latency") or {}).items():
        if not isinstance(stats, dict) or not stats.get("count"):
            continue
        lines.append(
            f"- {name}: count={stats['count']} p50={stats.get('p50_ms'):.2f} "
            f"p95={stats.get('p95_ms'):.2f} mean={stats.get('mean_ms'):.2f}"
        )
    return "\n".join(lines)


def _parse_bool_arg(value: object) -> bool:
    if isinstance(value, bool):
        return bool(value)
    raw = str(value).strip().lower()
    if raw in {"1", "true", "yes", "y", "on"}:
        return True
    if raw in {"0", "false", "no", "n", "off", ""}:
        return False
    return bool(raw)


def _build_dialog_v2_reranker_override(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    out: Dict[str, Any] = {}
    if bool(getattr(args, "dialog_v2_reranker_enabled", False)):
        out["enabled"] = True
    for arg_name, key in (
        ("dialog_v2_reranker_engine", "engine"),
        ("dialog_v2_reranker_stage", "stage"),
        ("dialog_v2_reranker_score_mode", "score_mode"),
        ("dialog_v2_reranker_llm_kind", "llm_kind"),
        ("dialog_v2_reranker_instruct", "instruct"),
    ):
        value = getattr(args, arg_name, None)
        if value is not None and str(value).strip():
            out[key] = str(value).strip()
    for arg_name, key in (
        ("dialog_v2_reranker_pool_size", "rerank_pool_size"),
    ):
        value = getattr(args, arg_name, None)
        if value is not None:
            out[key] = int(value)
    for arg_name, key in (
        ("dialog_v2_reranker_weight_base", "weight_base"),
        ("dialog_v2_reranker_weight_rerank", "weight_rerank"),
    ):
        value = getattr(args, arg_name, None)
        if value is not None:
            out[key] = float(value)
    return out or None


def _split_csv_items(raw_value: object) -> List[str]:
    return [part.strip().lower() for part in str(raw_value or "").split(",") if part.strip()]


def _build_dialog_v2_test_ablation(args: argparse.Namespace) -> Optional[Dict[str, Any]]:
    disabled_routes = set(_split_csv_items(getattr(args, "dialog_v2_test_disabled_routes", "")))
    disabled_backlinks = set(_split_csv_items(getattr(args, "dialog_v2_test_disabled_backlinks", "")))
    disabled_signals = set(_split_csv_items(getattr(args, "dialog_v2_test_disabled_signals", "")))

    legacy_route_map = (
        ("disable_event_route", "event"),
        ("disable_evidence_route", "evidence"),
        ("disable_knowledge_route", "knowledge"),
        ("disable_entity_route", "entity"),
        ("disable_time_route", "time"),
    )
    for legacy_flag, route_name in legacy_route_map:
        if bool(getattr(args, legacy_flag, False)):
            disabled_routes.add(route_name)

    if bool(getattr(args, "disable_event_route", False)):
        disabled_backlinks.add("event")
        disabled_signals.update({"event", "graph_signal"})
    if bool(getattr(args, "disable_evidence_route", False)):
        disabled_signals.update({"evidence", "graph_signal"})
    if bool(getattr(args, "disable_time_route", False)):
        disabled_signals.update({"time", "timestamp", "recency", "graph_signal"})

    source_native_only = bool(getattr(args, "dialog_v2_test_source_native_only", False))
    if bool(getattr(args, "disable_event_route", False)):
        source_native_only = True

    if not disabled_routes and not disabled_backlinks and not disabled_signals and not source_native_only:
        return None
    return {
        "disabled_routes": sorted(disabled_routes),
        "disabled_backlinks": sorted(disabled_backlinks),
        "disabled_signals": sorted(disabled_signals),
        "source_native_only": source_native_only,
    }


def _task_summary(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    by_task: Dict[str, Dict[str, Any]] = {}
    for row in rows:
        task = str(row.get("task") or "UNKNOWN")
        judge_score = row.get("j_score") or {}
        verdict: Optional[bool] = None
        try:
            if "binary_correct" in judge_score:
                verdict = bool(float(judge_score.get("binary_correct") or 0.0) >= 1.0)
            elif "score" in judge_score:
                verdict = bool(float(judge_score.get("score") or 0.0) >= 1.0)
            elif "label" in judge_score:
                verdict = str(judge_score.get("label") or "").strip().upper() == "CORRECT"
            elif "binary_label" in judge_score:
                verdict = str(judge_score.get("binary_label") or "").strip().upper() == "CORRECT"
        except Exception:
            verdict = None

        bucket = by_task.setdefault(task, {"count": 0, "correct": 0, "skipped": 0})
        if verdict is None:
            bucket["skipped"] += 1
            continue
        bucket["count"] += 1
        bucket["correct"] += int(bool(verdict))

    for bucket in by_task.values():
        count = int(bucket.get("count") or 0)
        correct = int(bucket.get("correct") or 0)
        bucket["accuracy"] = (correct / count) if count else None
    return dict(sorted(by_task.items(), key=lambda item: item[0]))


def _compute_locomo_binary_scores(by_task: Dict[str, Any]) -> Tuple[Optional[float], Dict[str, float]]:
    def _acc(task: str) -> float:
        bucket = by_task.get(task) if isinstance(by_task, dict) else None
        if not isinstance(bucket, dict):
            return 0.0
        value = bucket.get("accuracy")
        try:
            return float(value) if value is not None else 0.0
        except Exception:
            return 0.0

    per_category_accuracy: Dict[str, float] = {
        "Multi-Hop": _acc("L1"),
        "Temporal": _acc("L2"),
        "Open-Domain": _acc("L3"),
        "Single-Hop": _acc("L4"),
        "Adversarial": _acc("L5"),
    }

    present_core_acc: List[float] = []
    for task in ("L1", "L2", "L3", "L4"):
        bucket = by_task.get(task) if isinstance(by_task, dict) else None
        count = int((bucket or {}).get("count") or 0) if isinstance(bucket, dict) else 0
        if count > 0:
            present_core_acc.append(_acc(task))

    if not present_core_acc:
        return None, per_category_accuracy
    return sum(present_core_acc) / float(len(present_core_acc)), per_category_accuracy


def _load_llm_judge_module() -> Optional[Any]:
    try:
        judge_path = _ROOT / "benchmark" / "evaluation" / "llm_judge.py"
        spec = importlib.util.spec_from_file_location("llm_judge_local", judge_path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = module
        spec.loader.exec_module(module)  # type: ignore[call-arg]
        return module
    except Exception:
        return None


def build_judge_from_memory_config() -> Optional[Any]:
    judge_mod = _load_llm_judge_module()
    if judge_mod is None:
        return None
    JudgeConfig = getattr(judge_mod, "JudgeConfig", None)
    LLMJudge = getattr(judge_mod, "LLMJudge", None)
    if JudgeConfig is None or LLMJudge is None:
        return None

    cfg = load_memory_config()
    selected = get_llm_selection(cfg, "judge")
    provider = str(selected.get("provider") or "").strip().lower()
    model = str(selected.get("model") or "").strip()
    if not provider or not model:
        return None

    backend: Optional[str] = None
    if provider in {"openai", "openrouter", "anthropic", "gemini", "dashscope"}:
        backend = provider
    elif provider == "qwen":
        backend = "dashscope"
    if backend is None:
        return None

    try:
        config = JudgeConfig(backend=backend, model=model)  # type: ignore[call-arg]
        return LLMJudge(config)
    except Exception:
        return None


def _resolve_qa_target(args: argparse.Namespace) -> Tuple[Optional[Any], str]:
    if bool(args.use_server_answer):
        return None, "server"

    if str(args.llm_mode or "platform").strip().lower() == "byok":
        adapter = build_llm_from_byok(
            provider=str(args.byok_provider or ""),
            model=str(args.byok_model or ""),
            api_key=str(args.byok_api_key or ""),
            base_url=(str(args.byok_base_url) if args.byok_base_url else None),
        )
        model_info = f"{args.byok_provider}/{args.byok_model}" if adapter is not None else "unconfigured"
        return adapter, model_info

    cfg = load_memory_config()
    selected = get_llm_selection(cfg, "qa")
    model_info = "unconfigured"
    if selected.get("provider") and selected.get("model"):
        model_info = f"{selected['provider']}/{selected['model']}"
    adapter = build_llm_from_config(kind="qa")
    if adapter is None:
        selected = get_llm_selection(cfg, "text")
        if selected.get("provider") and selected.get("model"):
            model_info = f"{selected['provider']}/{selected['model']}"
        adapter = build_llm_from_config(kind="text")
    if adapter is None:
        adapter = build_llm_from_env()
        model_info = model_info if model_info != "unconfigured" else "env_fallback"
    return adapter, model_info


@dataclass
class OfficialQAResult:
    answer: str
    qa_latency_ms: float
    usage: Optional[Dict[str, Any]]
    prompt: Optional[Dict[str, Any]]
    error: Optional[str] = None
    attempts: int = 1


async def _generate_official_answer(
    *,
    llm_adapter: Optional[Any],
    question: LocomoQuestion,
    evidence_details: List[Dict[str, Any]],
    evidence_limit: int,
    prompt_style: str,
    llm_policy: str,
    save_prompt: bool,
    qa_retries: int,
    qa_retry_backoff_seconds: float,
    qa_required: bool,
) -> OfficialQAResult:
    prompt = build_official_prompt(
        query_id=question.query_id,
        question=question.text,
        ground_truth=question.ground_truth,
        category=question.category,
        evidence_details=evidence_details,
        evidence_limit=evidence_limit,
        prompt_style=prompt_style,
    )
    if not evidence_details:
        return OfficialQAResult(
            answer="No information available",
            qa_latency_ms=0.0,
            usage=None,
            prompt=({"system": prompt.system_prompt, "user": prompt.user_prompt} if save_prompt else None),
        )

    if llm_adapter is None:
        if str(llm_policy or "require").lower() == "require":
            exc = RuntimeError("official QA LLM is not configured")
            if bool(qa_required):
                raise exc
            return OfficialQAResult(
                answer="",
                qa_latency_ms=0.0,
                usage=None,
                prompt=({"system": prompt.system_prompt, "user": prompt.user_prompt} if save_prompt else None),
                error=_format_error(exc),
                attempts=0,
            )
        return OfficialQAResult(
            answer="No information available",
            qa_latency_ms=0.0,
            usage=None,
            prompt=({"system": prompt.system_prompt, "user": prompt.user_prompt} if save_prompt else None),
        )

    messages = []
    if prompt.system_prompt:
        messages.append({"role": "system", "content": prompt.system_prompt})
    messages.append({"role": "user", "content": prompt.user_prompt})

    start = time.perf_counter()
    max_attempts = max(1, int(qa_retries or 1))
    last_exc: Optional[BaseException] = None

    def _call() -> Tuple[str, Any]:
        return llm_adapter.generate_with_usage(messages, response_format=None)

    for attempt in range(1, max_attempts + 1):
        try:
            raw, usage_obj = await asyncio.to_thread(_call)
            qa_latency_ms = (time.perf_counter() - start) * 1000.0
            answer = postprocess_prediction(raw, category=question.category, answer_key=prompt.answer_key)
            return OfficialQAResult(
                answer=answer,
                qa_latency_ms=qa_latency_ms,
                usage=_llm_usage_to_dict(usage_obj),
                prompt=({"system": prompt.system_prompt, "user": prompt.user_prompt} if save_prompt else None),
                attempts=attempt,
            )
        except Exception as exc:
            last_exc = exc
            if attempt >= max_attempts or not _should_retry_qa_exception(exc):
                break
            await asyncio.sleep(float(qa_retry_backoff_seconds) * attempt)

    qa_latency_ms = (time.perf_counter() - start) * 1000.0
    if last_exc is None:
        last_exc = RuntimeError("official QA failed without exception context")
    if bool(qa_required):
        raise last_exc
    return OfficialQAResult(
        answer="",
        qa_latency_ms=qa_latency_ms,
        usage=None,
        prompt=({"system": prompt.system_prompt, "user": prompt.user_prompt} if save_prompt else None),
        error=_format_error(last_exc),
        attempts=max_attempts,
    )


class MemoryHttpClient:
    def __init__(self, *, base_url: str, tenant_id: str, api_token_header: str, api_token: str, signing_secret: str):
        self.base_url = str(base_url).rstrip("/")
        self.tenant_id = str(tenant_id)
        self.api_token_header = str(api_token_header or "X-API-Token")
        self.api_token = str(api_token or "")
        self.signing_secret = str(signing_secret or "")

    def _headers(self, *, path: str, body: bytes) -> Dict[str, str]:
        headers: Dict[str, str] = {"X-Tenant-ID": self.tenant_id, "Content-Type": "application/json"}
        if self.api_token:
            headers[self.api_token_header] = self.api_token
        if self.signing_secret:
            ts = int(time.time())
            headers["X-Signature-Ts"] = str(ts)
            headers["X-Signature"] = _sign_request(secret=self.signing_secret, ts=ts, path=path, body=body)
        return headers

    async def ingest_dialog_v1(self, client: httpx.AsyncClient, body_obj: Dict[str, Any]) -> Dict[str, Any]:
        path = "/ingest"
        body = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
        response = await client.post(f"{self.base_url}{path}", content=body, headers=self._headers(path=path, body=body))
        response.raise_for_status()
        return dict(response.json())

    async def ingest_job_status(self, client: httpx.AsyncClient, job_id: str) -> Dict[str, Any]:
        path = f"/ingest/jobs/{str(job_id).strip()}"
        headers: Dict[str, str] = {"X-Tenant-ID": self.tenant_id}
        if self.api_token:
            headers[self.api_token_header] = self.api_token
        response = await client.get(f"{self.base_url}{path}", headers=headers)
        response.raise_for_status()
        return dict(response.json())

    async def retrieval_dialog_v2(self, client: httpx.AsyncClient, body_obj: Dict[str, Any]) -> Dict[str, Any]:
        path = "/retrieval"
        body = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
        response = await client.post(f"{self.base_url}{path}", content=body, headers=self._headers(path=path, body=body))
        response.raise_for_status()
        return dict(response.json())


async def _run_one_sample(
    args: argparse.Namespace,
    *,
    raw_input: Path,
    sample_id: str,
    out_dir: Path,
    qa_adapter: Optional[Any],
    qa_model_info: str,
) -> int:
    sample = load_locomo_sample(raw_input, sample_id)
    questions = sample_to_questions(sample)
    if args.limit and int(args.limit) > 0:
        questions = questions[: int(args.limit)]

    tenant_id = str(args.tenant)
    session_id = str(sample_id)
    user_id = str(args.user_id).strip() if str(args.user_id or "").strip() else f"{str(args.user_prefix).rstrip('_')}_{session_id}"
    client_meta = _build_client_meta(args, user_id=user_id)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / f"results_{session_id}.jsonl"
    aggregate_path = out_dir / f"aggregate_{session_id}.json"
    report_path = out_dir / f"report_{session_id}.md"

    http_client = MemoryHttpClient(
        base_url=str(args.base_url),
        tenant_id=tenant_id,
        api_token_header=str(args.api_token_header),
        api_token=str(args.api_token),
        signing_secret=str(args.signing_secret),
    )

    write_latency_ms = 0.0
    try:
        if not bool(args.skip_session_write):
            turns = build_turns_for_session_write(sample)
            print(f"→ ingest: turns={len(turns)} session_id={session_id}", flush=True)
            ingest_start = time.perf_counter()
            ingest_timeout = httpx.Timeout(
                connect=float(args.connect_timeout_seconds),
                read=float(args.ingest_timeout_seconds),
                write=float(args.write_timeout_seconds),
                pool=float(args.pool_timeout_seconds),
            )
            async with httpx.AsyncClient(timeout=ingest_timeout) as client:
                ingest_body = {
                    "session_id": session_id,
                    "commit_id": (str(args.commit_id) if args.commit_id else session_id),
                    "user_tokens": [user_id],
                    "memory_domain": str(args.memory_domain),
                    "turns": turns,
                    "client_meta": dict(client_meta),
                    "llm_policy": str(args.llm_policy),
                }
                ingest_res = await http_client.ingest_dialog_v1(client, ingest_body)
                job_id = str(ingest_res.get("job_id") or "").strip()
                if not job_id:
                    raise RuntimeError(f"ingest missing job_id: {ingest_res}")
                deadline = time.time() + float(args.poll_timeout_seconds)
                while True:
                    if time.time() > deadline:
                        raise RuntimeError(f"poll_timeout: job_id={job_id}")
                    status = await http_client.ingest_job_status(client, job_id)
                    state = str(status.get("status") or "").upper()
                    if state in {"COMPLETED", "STAGE2_FAILED", "STAGE3_FAILED", "FAILED"}:
                        if state != "COMPLETED":
                            raise RuntimeError(f"ingest failed: {status}")
                        break
                    await asyncio.sleep(float(args.poll_interval_seconds))
            write_latency_ms = (time.perf_counter() - ingest_start) * 1000.0
            print(f"✓ ingest+poll completed in {write_latency_ms:.1f}ms", flush=True)
        else:
            print("↪ ingest skipped (--skip-session-write)", flush=True)
    except Exception as exc:
        run_errors.append(f"ingest_error: {_format_error(exc)}")

    retrieval_wall_ms: List[float] = []
    qa_stage_ms: List[float] = []
    total_stage_ms: List[float] = []
    per_api_ms: Dict[str, List[float]] = {}

    retrieval_prompt_tokens: List[float] = []
    retrieval_completion_tokens: List[float] = []
    retrieval_total_cost: List[float] = []
    qa_prompt_tokens: List[float] = []
    qa_completion_tokens: List[float] = []
    run_errors: List[str] = []

    judge = None
    judge_error: Optional[str] = None
    dialog_v2_test_ablation = _build_dialog_v2_test_ablation(args)
    if bool(args.judge):
        try:
            judge = build_judge_from_memory_config()
            if judge is None:
                judge_error = "judge_init_failed"
                if bool(args.judge_required):
                    raise RuntimeError(judge_error)
                print(f"⚠️ judge disabled (best-effort): {judge_error}", flush=True)
        except Exception as exc:
            judge = None
            judge_error = f"{type(exc).__name__}: {str(exc)[:240]}"
            if bool(args.judge_required):
                raise
            print(f"⚠️ judge disabled (best-effort): {judge_error}", flush=True)

    if run_errors:
        rows: List[Dict[str, Any]] = []
        by_task: Dict[str, Any] = {}
        official = aggregate_rows(rows)
        j_overall_binary, per_category_accuracy = _compute_locomo_binary_scores(by_task)
        judged = 0
        correct = 0
        judge_model_info = "n/a"
        if judge is not None:
            judge_model_info = f"{judge.config.backend}/{judge.config.model}"
        aggregate = _build_aggregate_payload(
            args=args,
            session_id=session_id,
            qa_model_info=qa_model_info,
            judge_model_info=judge_model_info,
            questions=questions,
            rows=rows,
            official=official,
            by_task=by_task,
            judge_enabled=bool(judge is not None),
            judge_error=judge_error,
            j_overall_binary=j_overall_binary,
            per_category_accuracy=per_category_accuracy,
            judged=judged,
            correct=correct,
            write_latency_ms=write_latency_ms,
            retrieval_wall_ms=retrieval_wall_ms,
            qa_stage_ms=qa_stage_ms,
            total_stage_ms=total_stage_ms,
            per_api_ms=per_api_ms,
            retrieval_prompt_tokens=retrieval_prompt_tokens,
            retrieval_completion_tokens=retrieval_completion_tokens,
            retrieval_total_cost=retrieval_total_cost,
            qa_prompt_tokens=qa_prompt_tokens,
            qa_completion_tokens=qa_completion_tokens,
            dialog_v2_test_ablation=dialog_v2_test_ablation,
            run_errors=run_errors,
        )
        aggregate_path.write_text(json.dumps(aggregate, ensure_ascii=False, indent=2), encoding="utf-8")
        report_path.write_text(_render_report_md(aggregate), encoding="utf-8")
        print(f"⚠️ partial aggregate -> {aggregate_path}", flush=True)
        return 1

    rows: List[Dict[str, Any]] = []
    concurrency = max(1, int(args.concurrency or 1))
    sem = asyncio.Semaphore(concurrency)
    lock = asyncio.Lock()
    dialog_v2_reranker_override = _build_dialog_v2_reranker_override(args)

    request_timeout = httpx.Timeout(
        connect=float(args.connect_timeout_seconds),
        read=float(args.timeout_seconds),
        write=float(args.write_timeout_seconds),
        pool=float(args.pool_timeout_seconds),
    )

    async def _run_one_query(question: LocomoQuestion, client: httpx.AsyncClient, file_obj: Any) -> None:
        nonlocal judge_error
        async with sem:
            try:
                started = time.perf_counter()
                body_obj = {
                    "query": question.text,
                    "user_tokens": [user_id],
                    "memory_domain": str(args.memory_domain),
                    "strategy": str(args.strategy or "dialog_v2"),
                    "debug": True,
                    "with_answer": bool(args.use_server_answer),
                    "task": str(question.task),
                    "llm_policy": str(args.llm_policy),
                    "backend": str(args.backend),
                    "tkg_explain": bool(args.tkg_explain),
                    "client_meta": dict(client_meta),
                }
                if not getattr(args, "no_run_id", False):
                    body_obj["run_id"] = session_id
                if args.topk is not None:
                    body_obj["topk"] = int(args.topk)
                if bool(getattr(args, "disable_event_route", False)):
                    body_obj["enable_event_route"] = False
                if bool(getattr(args, "disable_evidence_route", False)):
                    body_obj["enable_evidence_route"] = False
                if bool(getattr(args, "disable_knowledge_route", False)):
                    body_obj["enable_knowledge_route"] = False
                if bool(getattr(args, "disable_entity_route", False)):
                    body_obj["enable_entity_route"] = False
                if bool(getattr(args, "disable_time_route", False)):
                    body_obj["enable_time_route"] = False
                if isinstance(dialog_v2_reranker_override, dict):
                    body_obj["dialog_v2_reranker"] = dict(dialog_v2_reranker_override)
                if isinstance(dialog_v2_test_ablation, dict):
                    body_obj["dialog_v2_test_ablation"] = dict(dialog_v2_test_ablation)

                response: Optional[Dict[str, Any]] = None
                last_exc: Optional[BaseException] = None
                for attempt in range(1, max(1, int(args.query_retries or 1)) + 1):
                    try:
                        response = await http_client.retrieval_dialog_v2(client, body_obj)
                        last_exc = None
                        break
                    except (httpx.ReadTimeout, httpx.ReadError, httpx.ConnectError, httpx.RemoteProtocolError, httpx.HTTPStatusError) as exc:
                        last_exc = exc
                        if attempt >= max(1, int(args.query_retries or 1)):
                            break
                        await asyncio.sleep(float(args.retry_backoff_seconds) * attempt)

                retrieval_ms = (time.perf_counter() - started) * 1000.0
                if response is None:
                    row = {
                        "sample_id": session_id,
                        "query_id": question.query_id,
                        "task": question.task,
                        "official_category": question.category,
                        "question": question.text,
                        "ground_truth": question.ground_truth,
                        "answer": "",
                        "retrieval_error": _format_error(last_exc) if last_exc else "unknown_error",
                        "official_f1": 0.0,
                        "official_recall": None,
                        "retrieval_total_ms": retrieval_ms,
                        "qa_latency_ms": 0.0,
                        "total_latency_ms": retrieval_ms,
                        "answer_source": ("server" if bool(args.use_server_answer) else f"{canonical_prompt_style(str(args.qa_prompt_style))}_local"),
                    }
                    async with lock:
                        rows.append(row)
                        file_obj.write(json.dumps(row, ensure_ascii=False) + "\n")
                    return

                evidence_ids = list(response.get("evidence") or [])
                evidence_details = list(response.get("evidence_details") or [])
                qa_result: Optional[OfficialQAResult] = None
                answer_text = str(response.get("answer") or "")
                if bool(args.use_server_answer):
                    qa_result = OfficialQAResult(answer=answer_text, qa_latency_ms=0.0, usage=None, prompt=None)
                else:
                    qa_result = await _generate_official_answer(
                        llm_adapter=qa_adapter,
                        question=question,
                        evidence_details=evidence_details,
                        evidence_limit=int(args.official_evidence_cap),
                        prompt_style=str(args.qa_prompt_style),
                        llm_policy=str(args.llm_policy),
                        save_prompt=bool(args.save_prompts),
                        qa_retries=int(args.qa_retries),
                        qa_retry_backoff_seconds=float(args.qa_retry_backoff_seconds),
                        qa_required=bool(args.qa_required),
                    )
                    answer_text = qa_result.answer

                total_ms = (time.perf_counter() - started) * 1000.0
                evaluation_evidence = list(response.get("evaluation_evidence") or [])
                raw_context_ids = event_ids_to_dia_ids(session_id, evaluation_evidence or evidence_ids)
                official_recall = compute_context_recall(question.evidence_refs, raw_context_ids)
                gold_hit = _compute_gold_hit(question.evidence_refs, raw_context_ids)
                official_f1 = score_prediction(
                    category=question.category,
                    prediction=answer_text,
                    ground_truth=question.ground_truth,
                )
                row = {
                    "sample_id": session_id,
                    "query_id": question.query_id,
                    "task": question.task,
                    "official_category": question.category,
                    "question": question.text,
                    "ground_truth": question.ground_truth,
                    "gold_evidence": list(question.evidence_refs),
                    "gold_evidence_ids": list(question.evidence_ids),
                    "retrieved_context_ids": raw_context_ids,
                    "gold_hit": gold_hit,
                    "answer": answer_text,
                    "evidence": evidence_ids,
                    "evaluation_evidence": evaluation_evidence,
                    "evidence_details": evidence_details,
                    "debug": response.get("debug") or {},
                    "official_f1": official_f1,
                    "official_recall": official_recall,
                    "retrieval_total_ms": retrieval_ms,
                    "qa_latency_ms": (qa_result.qa_latency_ms if qa_result is not None else 0.0),
                    "total_latency_ms": total_ms,
                    "answer_source": ("server" if bool(args.use_server_answer) else f"{canonical_prompt_style(str(args.qa_prompt_style))}_local"),
                }
                if qa_result is not None:
                    row["qa_attempts"] = int(qa_result.attempts)
                    if qa_result.error:
                        row["qa_error"] = qa_result.error
                if judge is not None:
                    try:
                        if not row.get("qa_error"):
                            judge_result = await asyncio.to_thread(
                                judge.evaluate_binary,
                                question.text,
                                answer_text,
                                question.ground_truth,
                            )
                            if hasattr(judge_result, "to_dict"):
                                row["j_score"] = judge_result.to_dict()
                            elif isinstance(judge_result, dict):
                                row["j_score"] = judge_result
                    except Exception as exc:
                        row["j_score_error"] = _format_error(exc)
                        async with lock:
                            if judge_error is None:
                                judge_error = row["j_score_error"]
                        if bool(args.judge_required):
                            raise
                if isinstance(response.get("usage"), dict):
                    row["retrieval_usage"] = response.get("usage")
                if qa_result and qa_result.usage:
                    row["qa_usage"] = qa_result.usage
                if qa_result and qa_result.prompt:
                    row["official_prompt"] = qa_result.prompt

                calls = (row.get("debug") or {}).get("executed_calls") or []

                async with lock:
                    retrieval_wall_ms.append(retrieval_ms)
                    qa_stage_ms.append(float(row.get("qa_latency_ms") or 0.0))
                    total_stage_ms.append(total_ms)

                    for call in calls:
                        if not isinstance(call, dict):
                            continue
                        api = str(call.get("api") or "")
                        latency = call.get("latency_ms")
                        if api and latency is not None:
                            per_api_ms.setdefault(api, []).append(float(latency))

                    retrieval_pt = _usage_value(response, "usage", "total", "prompt_tokens")
                    retrieval_ct = _usage_value(response, "usage", "total", "completion_tokens")
                    retrieval_cost = _usage_value(response, "usage", "total", "cost_usd")
                    if retrieval_pt is not None:
                        retrieval_prompt_tokens.append(retrieval_pt)
                    if retrieval_ct is not None:
                        retrieval_completion_tokens.append(retrieval_ct)
                    if retrieval_cost is not None:
                        retrieval_total_cost.append(retrieval_cost)

                    if qa_result and qa_result.usage:
                        qa_pt = qa_result.usage.get("prompt_tokens")
                        qa_ct = qa_result.usage.get("completion_tokens")
                        if qa_pt is not None:
                            qa_prompt_tokens.append(float(qa_pt))
                        if qa_ct is not None:
                            qa_completion_tokens.append(float(qa_ct))

                    rows.append(row)
                    file_obj.write(json.dumps(row, ensure_ascii=False) + "\n")
            except Exception as exc:
                row = {
                    "sample_id": session_id,
                    "query_id": question.query_id,
                    "task": question.task,
                    "official_category": question.category,
                    "question": question.text,
                    "ground_truth": question.ground_truth,
                    "answer": "",
                    "official_f1": 0.0,
                    "official_recall": None,
                    "retrieval_total_ms": 0.0,
                    "qa_latency_ms": 0.0,
                    "total_latency_ms": 0.0,
                    "answer_source": ("server" if bool(args.use_server_answer) else f"{canonical_prompt_style(str(args.qa_prompt_style))}_local"),
                    "unexpected_error": _format_error(exc),
                }
                async with lock:
                    rows.append(row)
                    file_obj.write(json.dumps(row, ensure_ascii=False) + "\n")
                if bool(args.qa_required) or bool(args.judge_required):
                    raise

    with results_path.open("w", encoding="utf-8") as file_obj:
        async with httpx.AsyncClient(timeout=request_timeout) as client:
            tasks = [asyncio.create_task(_run_one_query(question, client, file_obj)) for question in questions]
            results = await asyncio.gather(*tasks, return_exceptions=True)
            for item in results:
                if isinstance(item, BaseException):
                    run_errors.append(_format_error(item))

    official = aggregate_rows(rows)
    by_task = (_task_summary(rows) if judge is not None else {})
    j_overall_binary, per_category_accuracy = _compute_locomo_binary_scores(by_task)
    judged = sum(int((bucket or {}).get("count") or 0) for bucket in by_task.values()) if by_task else 0
    correct = sum(int((bucket or {}).get("correct") or 0) for bucket in by_task.values()) if by_task else 0
    judge_model_info = "n/a"
    if judge is not None:
        judge_model_info = f"{judge.config.backend}/{judge.config.model}"
    aggregate = _build_aggregate_payload(
        args=args,
        session_id=session_id,
        qa_model_info=qa_model_info,
        judge_model_info=judge_model_info,
        questions=questions,
        rows=rows,
        official=official,
        by_task=by_task,
        judge_enabled=bool(judge is not None),
        judge_error=judge_error,
        j_overall_binary=j_overall_binary,
        per_category_accuracy=per_category_accuracy,
        judged=judged,
        correct=correct,
        write_latency_ms=write_latency_ms,
        retrieval_wall_ms=retrieval_wall_ms,
        qa_stage_ms=qa_stage_ms,
        total_stage_ms=total_stage_ms,
        per_api_ms=per_api_ms,
        retrieval_prompt_tokens=retrieval_prompt_tokens,
        retrieval_completion_tokens=retrieval_completion_tokens,
        retrieval_total_cost=retrieval_total_cost,
        qa_prompt_tokens=qa_prompt_tokens,
        qa_completion_tokens=qa_completion_tokens,
        dialog_v2_test_ablation=dialog_v2_test_ablation,
        run_errors=run_errors,
    )
    aggregate_path.write_text(json.dumps(aggregate, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.write_text(_render_report_md(aggregate), encoding="utf-8")

    print(f"✓ wrote {len(questions)} rows -> {results_path}", flush=True)
    print(f"✓ aggregate -> {aggregate_path}", flush=True)
    return 1 if run_errors else 0


async def _run(args: argparse.Namespace) -> int:
    raw_input = Path(args.input)
    sample_ids = _resolve_sample_ids(raw_input, str(args.sample_id).strip())
    _apply_default_isolation(args, sample_ids)
    qa_adapter, qa_model_info = _resolve_qa_target(args)

    if not bool(args.keep_proxies):
        for key in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"]:
            os.environ.pop(key, None)
        os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1")

    if not args.output_dir:
        dest_root = Path("benchmark/suites/locomo/outputs")
        seq = _get_next_seq(dest_root)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        sid_part = "_all" if str(args.sample_id).strip() == "0" else f"_{str(args.sample_id).strip()}"
        tag_part = ""
        if args.run_tag:
            safe_tag = re.sub(r"[^a-zA-Z0-9_\\-]", "", str(args.run_tag).strip())
            if safe_tag:
                tag_part = f"_{safe_tag}"
        args.output_dir = str(dest_root / f"run_{seq:03d}_{ts}{sid_part}{tag_part}")
        print(f"ℹ️ Auto-generated output dir: {args.output_dir}", flush=True)

    base_out_dir = Path(args.output_dir)
    for index, sample_id in enumerate(sample_ids, 1):
        print(f"=== [{index}/{len(sample_ids)}] sample_id={sample_id} ===", flush=True)
        sample_out_dir = base_out_dir if len(sample_ids) == 1 else base_out_dir / sample_id
        rc = await _run_one_sample(
            args,
            raw_input=raw_input,
            sample_id=sample_id,
            out_dir=sample_out_dir,
            qa_adapter=qa_adapter,
            qa_model_info=qa_model_info,
        )
        if rc != 0:
            return rc
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="LoCoMo official-aligned E2E benchmark via Memory HTTP APIs.")
    parser.add_argument("--input", default="benchmark/data/locomo/raw/locomo10.json")
    parser.add_argument("--sample-id", default="conv-26", help='LoCoMo sample_id. Use "0" to run all.')
    parser.add_argument("--output-dir", default=None)
    parser.add_argument("--run-tag", default="")
    parser.add_argument("--limit", default=0, type=int)

    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    parser.add_argument("--timeout-seconds", default=120, type=float)
    parser.add_argument("--ingest-timeout-seconds", default=120, type=float)
    parser.add_argument("--connect-timeout-seconds", default=10, type=float)
    parser.add_argument("--write-timeout-seconds", default=60, type=float)
    parser.add_argument("--pool-timeout-seconds", default=10, type=float)
    parser.add_argument("--poll-interval-seconds", default=5, type=float)
    parser.add_argument("--poll-timeout-seconds", default=3600, type=float)
    parser.add_argument("--api-token-header", default="X-API-Token")
    parser.add_argument("--api-token", default="")
    parser.add_argument("--signing-secret", default="")

    parser.add_argument("--tenant", default="auto", help='Tenant ID for isolation. Default "auto" generates a unique tenant per run.')
    parser.add_argument("--user-prefix", default="locomo_user")
    parser.add_argument("--user-id", default="")
    parser.add_argument("--memory-domain", default="dialog")
    parser.add_argument("--memory-policy", default="user")
    parser.add_argument("--commit-id", default="auto", help='Commit ID for ingest dedupe isolation. Default "auto" generates a unique commit_id per run.')

    parser.add_argument("--skip-session-write", action="store_true")
    parser.add_argument("--overwrite-existing", action="store_true")
    parser.add_argument("--backend", default="tkg", choices=["tkg", "memory"])
    parser.add_argument("--strategy", default="dialog_v2", choices=["dialog_v1", "dialog_v2", "dialog_v2_test"])
    parser.add_argument("--tkg-explain", action="store_true")
    parser.add_argument("--topk", default=None, type=int)
    parser.add_argument("--concurrency", default=1, type=int)
    parser.add_argument("--query-retries", default=2, type=int)
    parser.add_argument("--retry-backoff-seconds", default=1.0, type=float)
    parser.add_argument("--qa-retries", default=3, type=int)
    parser.add_argument("--qa-retry-backoff-seconds", default=2.0, type=float)
    parser.add_argument("--keep-proxies", action="store_true")
    parser.add_argument("--save-prompts", action="store_true")
    parser.add_argument("--official-evidence-cap", default=20, type=int)
    parser.add_argument("--use-server-answer", action="store_true", help="Use Memory Service built-in QA instead of local official prompt.")
    parser.add_argument("--qa-prompt-style", default="omnimemory", choices=["omnimemory", "moyan", "memos", "ever_memos"])
    parser.add_argument("--judge", action="store_true", help="Evaluate generated answers with LLM-as-a-judge and report accuracy/J-overall.")
    parser.add_argument("--judge-required", action="store_true", help="Fail fast if judge cannot be initialized or evaluated.")
    parser.add_argument("--qa-required", action="store_true", help="Fail fast if local QA cannot be generated after retries.")
    parser.add_argument("--llm-policy", default="require", choices=["require", "best_effort"])
    parser.add_argument("--dialog-v2-reranker-enabled", action="store_true")
    parser.add_argument("--dialog-v2-reranker-engine", default=None)
    parser.add_argument("--dialog-v2-reranker-stage", default=None)
    parser.add_argument("--dialog-v2-reranker-score-mode", default=None)
    parser.add_argument("--dialog-v2-reranker-llm-kind", default=None)
    parser.add_argument("--dialog-v2-reranker-pool-size", default=None, type=int)
    parser.add_argument("--dialog-v2-reranker-weight-base", default=None, type=float)
    parser.add_argument("--dialog-v2-reranker-weight-rerank", default=None, type=float)
    parser.add_argument("--dialog-v2-reranker-instruct", default=None)
    parser.add_argument("--disable-event-route", action="store_true")
    parser.add_argument("--disable-evidence-route", action="store_true")
    parser.add_argument("--disable-knowledge-route", action="store_true")
    parser.add_argument("--disable-entity-route", action="store_true")
    parser.add_argument("--disable-time-route", action="store_true")
    parser.add_argument("--dialog-v2-test-disabled-routes", default="")
    parser.add_argument("--dialog-v2-test-disabled-backlinks", default="")
    parser.add_argument("--dialog-v2-test-disabled-signals", default="")
    parser.add_argument("--dialog-v2-test-source-native-only", action="store_true")

    parser.add_argument("--llm-mode", default="platform", choices=["platform", "byok"])
    parser.add_argument("--byok-provider", default="")
    parser.add_argument("--byok-model", default="")
    parser.add_argument("--byok-api-key", default="")
    parser.add_argument("--byok-base-url", default="")

    parser.add_argument(
        "--stage2-enabled",
        nargs="?",
        const=True,
        default=None,
        type=_parse_bool_arg,
        help="Set client_meta.stage2_enabled; omit value => true.",
    )
    parser.add_argument(
        "--stage3-extract",
        nargs="?",
        const=True,
        default=None,
        type=_parse_bool_arg,
        help="Set client_meta.stage3_extract; omit value => true.",
    )
    parser.add_argument("--no-run-id", action="store_true")

    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
