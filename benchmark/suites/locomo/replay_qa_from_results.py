#!/usr/bin/env python3
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from dotenv import load_dotenv

_ROOT = Path(__file__).resolve().parents[3]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))
load_dotenv(_ROOT / ".env")

from benchmark.suites.locomo.dataset import LocomoQuestion
from benchmark.suites.locomo.official_metrics import aggregate_rows, score_prediction
from benchmark.suites.locomo.official_protocol import canonical_prompt_style
from benchmark.suites.locomo.run_e2e import (
    _build_aggregate_payload,
    _compute_locomo_binary_scores,
    _generate_official_answer,
    _get_next_seq,
    _render_report_md,
    _resolve_qa_target,
    _task_summary,
    build_judge_from_memory_config,
)


def _load_rows(path: Path) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as handle:
        for line in handle:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def _question_from_row(row: Dict[str, Any]) -> LocomoQuestion:
    return LocomoQuestion(
        query_id=str(row.get("query_id") or ""),
        text=str(row.get("question") or ""),
        ground_truth=str(row.get("ground_truth") or ""),
        category=int(row.get("official_category") or 1),
        task=str(row.get("task") or f"L{int(row.get('official_category') or 1)}"),
        evidence_refs=list(row.get("gold_evidence") or []),
        evidence_ids=list(row.get("gold_evidence_ids") or []),
    )


def _source_meta(source_aggregate: Optional[Path]) -> Dict[str, Any]:
    if source_aggregate and source_aggregate.exists():
        try:
            payload = json.loads(source_aggregate.read_text(encoding="utf-8"))
            meta = payload.get("meta")
            if isinstance(meta, dict):
                return meta
        except Exception:
            pass
    return {}


def _collect_usage_metric(usage: Optional[Dict[str, Any]], key: str) -> Optional[float]:
    if not isinstance(usage, dict):
        return None
    try:
        value = usage.get(key)
        return float(value) if value is not None else None
    except Exception:
        return None


async def _run(args: argparse.Namespace) -> int:
    if not bool(args.keep_proxies):
        for key in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"]:
            os.environ.pop(key, None)
        os.environ.setdefault("NO_PROXY", "localhost,127.0.0.1")

    source_results = Path(args.source_results)
    rows_in = _load_rows(source_results)
    if not rows_in:
        raise RuntimeError(f"no rows found in {source_results}")

    source_aggregate = Path(args.source_aggregate) if args.source_aggregate else source_results.with_name(
        source_results.name.replace("results_", "aggregate_").replace(".jsonl", ".json")
    )
    meta = _source_meta(source_aggregate if source_aggregate.exists() else None)

    qa_adapter, qa_model_info = _resolve_qa_target(args)
    judge = build_judge_from_memory_config() if bool(args.judge) else None
    judge_error: Optional[str] = None
    if bool(args.judge) and judge is None and bool(args.judge_required):
        raise RuntimeError("judge requested but unavailable from memory config")
    if bool(args.judge) and judge is None:
        judge_error = "judge unavailable from memory config"

    sample_id = str(rows_in[0].get("sample_id") or "")
    questions = [_question_from_row(row) for row in rows_in]

    if not args.output_dir:
        dest_root = Path("benchmark/suites/locomo/outputs")
        seq = _get_next_seq(dest_root)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        tag = re.sub(r"[^a-zA-Z0-9_\\-]", "", str(args.run_tag or "qa_replay"))
        args.output_dir = str(dest_root / f"run_{seq:03d}_{ts}_{sample_id}_{tag}")

    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    results_path = out_dir / f"results_{sample_id}.jsonl"
    aggregate_path = out_dir / f"aggregate_{sample_id}.json"
    report_path = out_dir / f"report_{sample_id}.md"

    rows_out: List[Dict[str, Any]] = []
    lock = asyncio.Lock()
    sem = asyncio.Semaphore(max(1, int(args.concurrency or 1)))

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

    async def _process(row: Dict[str, Any], question: LocomoQuestion, file_obj: Any) -> None:
        async with sem:
            qa_result = await _generate_official_answer(
                llm_adapter=qa_adapter,
                question=question,
                evidence_details=list(row.get("evidence_details") or []),
                evidence_limit=int(args.official_evidence_cap),
                prompt_style=str(args.qa_prompt_style),
                llm_policy=str(args.llm_policy),
                save_prompt=bool(args.save_prompts),
                qa_retries=int(args.qa_retries),
                qa_retry_backoff_seconds=float(args.qa_retry_backoff_seconds),
                qa_required=bool(args.qa_required),
            )

            out_row = dict(row)
            for key in ("qa_error", "j_score_error", "unexpected_error", "j_score"):
                out_row.pop(key, None)
            if not bool(args.save_prompts):
                out_row.pop("qa_prompt", None)

            out_row["answer"] = qa_result.answer
            out_row["official_f1"] = score_prediction(
                category=question.category,
                prediction=qa_result.answer,
                ground_truth=question.ground_truth,
            )
            out_row["qa_latency_ms"] = qa_result.qa_latency_ms
            out_row["qa_usage"] = qa_result.usage
            out_row["qa_attempts"] = qa_result.attempts
            out_row["answer_source"] = f"{canonical_prompt_style(str(args.qa_prompt_style))}_local"
            out_row["total_latency_ms"] = float(row.get("retrieval_total_ms") or 0.0) + float(qa_result.qa_latency_ms or 0.0)
            if qa_result.prompt is not None:
                out_row["qa_prompt"] = qa_result.prompt
            if qa_result.error:
                out_row["qa_error"] = qa_result.error

            if judge is not None and qa_result.answer and not qa_result.error:
                try:
                    judge_result = await asyncio.to_thread(
                        judge.evaluate_binary,
                        question=question.text,
                        generated_answer=qa_result.answer,
                        gold_answer=question.ground_truth,
                    )
                    out_row["j_score"] = judge_result.to_dict()
                except Exception as exc:
                    out_row["j_score_error"] = f"{type(exc).__name__}: {str(exc)[:240]}"

            async with lock:
                rows_out.append(out_row)
                file_obj.write(json.dumps(out_row, ensure_ascii=False) + "\n")

                retrieval_ms = row.get("retrieval_total_ms")
                if retrieval_ms is not None:
                    retrieval_wall_ms.append(float(retrieval_ms))
                qa_stage_ms.append(float(qa_result.qa_latency_ms or 0.0))
                total_stage_ms.append(float(out_row["total_latency_ms"]))

                retrieval_usage = row.get("retrieval_usage")
                if isinstance(retrieval_usage, dict):
                    for key, bucket in (
                        ("prompt_tokens", retrieval_prompt_tokens),
                        ("completion_tokens", retrieval_completion_tokens),
                        ("cost_usd", retrieval_total_cost),
                    ):
                        value = _collect_usage_metric(retrieval_usage, key)
                        if value is not None:
                            bucket.append(value)

                if isinstance(qa_result.usage, dict):
                    for key, bucket in (
                        ("prompt_tokens", qa_prompt_tokens),
                        ("completion_tokens", qa_completion_tokens),
                    ):
                        value = _collect_usage_metric(qa_result.usage, key)
                        if value is not None:
                            bucket.append(value)

    with results_path.open("w", encoding="utf-8") as file_obj:
        tasks = [asyncio.create_task(_process(row, question, file_obj)) for row, question in zip(rows_in, questions)]
        results = await asyncio.gather(*tasks, return_exceptions=True)
        for item in results:
            if isinstance(item, BaseException):
                run_errors.append(f"{type(item).__name__}: {str(item)[:240]}")

    rows_out.sort(key=lambda row: str(row.get("query_id") or ""))
    results_path.write_text(
        "\n".join(json.dumps(row, ensure_ascii=False) for row in rows_out) + ("\n" if rows_out else ""),
        encoding="utf-8",
    )

    official = aggregate_rows(rows_out)
    by_task = (_task_summary(rows_out) if judge is not None else {})
    j_overall_binary, per_category_accuracy = _compute_locomo_binary_scores(by_task)
    judged = sum(int((bucket or {}).get("count") or 0) for bucket in by_task.values()) if by_task else 0
    correct = sum(int((bucket or {}).get("correct") or 0) for bucket in by_task.values()) if by_task else 0
    judge_model_info = "n/a"
    if judge is not None:
        judge_model_info = f"{judge.config.backend}/{judge.config.model}"

    aggregate = _build_aggregate_payload(
        args=args,
        session_id=sample_id,
        qa_model_info=qa_model_info,
        judge_model_info=judge_model_info,
        questions=questions,
        rows=rows_out,
        official=official,
        by_task=by_task,
        judge_enabled=bool(judge is not None),
        judge_error=judge_error,
        j_overall_binary=j_overall_binary,
        per_category_accuracy=per_category_accuracy,
        judged=judged,
        correct=correct,
        write_latency_ms=0.0,
        retrieval_wall_ms=retrieval_wall_ms,
        qa_stage_ms=qa_stage_ms,
        total_stage_ms=total_stage_ms,
        per_api_ms=per_api_ms,
        retrieval_prompt_tokens=retrieval_prompt_tokens,
        retrieval_completion_tokens=retrieval_completion_tokens,
        retrieval_total_cost=retrieval_total_cost,
        qa_prompt_tokens=qa_prompt_tokens,
        qa_completion_tokens=qa_completion_tokens,
        run_errors=run_errors,
    )
    aggregate_meta = aggregate.get("meta")
    if isinstance(aggregate_meta, dict):
        aggregate_meta["source_results"] = str(source_results)
        if meta.get("tenant_id"):
            aggregate_meta["tenant_id"] = str(meta.get("tenant_id"))
        if meta.get("commit_id"):
            aggregate_meta["commit_id"] = str(meta.get("commit_id"))

    aggregate_path.write_text(json.dumps(aggregate, ensure_ascii=False, indent=2), encoding="utf-8")
    report_path.write_text(_render_report_md(aggregate), encoding="utf-8")

    print(f"source_results={source_results}")
    print(f"replayed_rows={len(rows_out)}")
    print(f"results={results_path}")
    print(f"aggregate={aggregate_path}")
    print(f"report={report_path}")
    if aggregate.get("accuracy") is not None:
        print(f"accuracy={float(aggregate['accuracy']):.4f}")
    official_payload = aggregate.get("official") if isinstance(aggregate.get("official"), dict) else {}
    if official_payload.get("overall_f1") is not None:
        print(f"official_f1={float(official_payload['overall_f1']):.4f}")
    if aggregate.get("j_overall_binary") is not None:
        print(f"j_overall_binary={float(aggregate['j_overall_binary']):.4f}")
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="Replay LoCoMo QA from existing results.jsonl without rerunning retrieval.")
    parser.add_argument("--source-results", required=True)
    parser.add_argument("--source-aggregate", default="")
    parser.add_argument("--output-dir", default="")
    parser.add_argument("--run-tag", default="qa_replay")
    parser.add_argument("--qa-prompt-style", default="omnimemory", choices=["omnimemory", "moyan", "memos", "ever_memos"])
    parser.add_argument("--concurrency", default=5, type=int)
    parser.add_argument("--official-evidence-cap", default=20, type=int)
    parser.add_argument("--judge", action="store_true")
    parser.add_argument("--judge-required", action="store_true")
    parser.add_argument("--qa-required", action="store_true")
    parser.add_argument("--save-prompts", action="store_true")
    parser.add_argument("--qa-retries", default=3, type=int)
    parser.add_argument("--qa-retry-backoff-seconds", default=2.0, type=float)
    parser.add_argument("--llm-policy", default="require", choices=["require", "best_effort"])
    parser.add_argument("--use-server-answer", action="store_true")
    parser.add_argument("--tenant", default="replay")
    parser.add_argument("--commit-id", default="replay")
    parser.add_argument("--llm-mode", default="platform", choices=["platform", "byok"])
    parser.add_argument("--byok-provider", default="")
    parser.add_argument("--byok-model", default="")
    parser.add_argument("--byok-api-key", default="")
    parser.add_argument("--byok-base-url", default="")
    parser.add_argument("--keep-proxies", action="store_true")
    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
