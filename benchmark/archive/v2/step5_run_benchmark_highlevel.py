#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests",
# ]
# ///
from __future__ import annotations

import argparse
import json
import os
import random
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.memory import HttpMemoryPort  # type: ignore
from modules.memory.retrieval import retrieval as retrieval_dialog_v1  # type: ignore
from benchmark.shared.adapters.base import Query as QueryObj
from benchmark.shared.evaluation.llm_judge import JudgeConfig, LLMJudge
from benchmark.shared.evaluation.metrics import aggregate_metrics, compute_metrics


def log(msg: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] {msg}")


def _load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def _pick_samples(queries: List[Dict[str, Any]], *, sample_ids: List[str], limit: int) -> List[Dict[str, Any]]:
    out = [q for q in queries if str((q.get("metadata") or {}).get("sample_id") or "") in set(sample_ids)]
    if limit and len(out) > limit:
        random.seed(42)
        out = random.sample(out, limit)
    return out


def main() -> int:
    # Disable proxies (same as V1 step5).
    for key in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"]:
        os.environ.pop(key, None)

    p = argparse.ArgumentParser(description="Benchmark V2 Step5: run high-level dialog_v1 retrieval (TKG backend).")
    p.add_argument("--queries", required=True, help="Path to queries.jsonl (from step1)")
    p.add_argument("--base-url", default="http://127.0.0.1:8000")
    p.add_argument("--tenant", default="locomo_bench")
    p.add_argument("--sample-ids", default="conv-26,conv-30", help="Comma-separated sample_id list")
    p.add_argument("--count", type=int, default=20)
    p.add_argument("--enable-judge", action="store_true")
    args = p.parse_args()

    queries_all = _load_jsonl(Path(args.queries))
    sample_ids = [s.strip() for s in str(args.sample_ids or "").split(",") if s.strip()]
    queries = _pick_samples(queries_all, sample_ids=sample_ids, limit=int(args.count))
    log(f"Loaded {len(queries)} queries for samples={sample_ids}")

    judge = None
    if args.enable_judge:
        or_key = os.environ.get("OPENROUTER_API_KEY", "")
        judge_model = os.environ.get("OPENROUTER_JUDGE_MODEL") or os.environ.get("OPENROUTER_MODEL") or "openai/gpt-4o-mini"
        judge = LLMJudge(JudgeConfig(backend="openrouter", model=judge_model, api_key=or_key, temperature=0.0))
        log("Judge enabled")

    port = HttpMemoryPort(base_url=str(args.base_url), tenant_id=str(args.tenant))

    all_metrics: List[Dict[str, Any]] = []
    for q in queries:
        qtext = str(q.get("text") or "")
        meta = q.get("metadata") or {}
        sample_id = str(meta.get("sample_id") or "")
        user_token = f"locomo_user_{sample_id}"

        # run async via asyncio
        import asyncio

        ans = asyncio.run(
            retrieval_dialog_v1(
                port,
                tenant_id=str(args.tenant),
                user_tokens=[user_token],
                query=qtext,
                strategy="dialog_v1",
                topk=30,
                memory_domain="dialog",
                user_match="all",
                debug=True,
                with_answer=True,
                task=str(q.get("task") or "GENERAL"),
                llm_policy="best_effort",
                backend="tkg",
                tkg_explain=True,
                tkg_explain_topn=5,
            )
        )

        query_obj = QueryObj(
            query_id=str(q.get("query_id") or ""),
            text=qtext,
            task=str(q.get("task") or "L1"),
            metadata={
                "ground_truth": str(q.get("ground_truth") or ""),
                "evidence_ids": list(q.get("evidence_ids") or []),
                "raw_evidence": list((meta or {}).get("raw_evidence") or []),
                "sample_id": sample_id,
            },
            top_k=10,
        )

        # Build retrieval dict expected by compute_metrics (candidates list of event_id).
        candidates = [{"event_id": str(eid)} for eid in list(ans.get("evidence") or [])]
        retrieval_obj = {"query_id": query_obj.query_id, "candidates": candidates}

        # Offline metrics
        metrics = compute_metrics(query_obj, retrieval_obj, ans)

        # Optional soft J-Score (requires network judge)
        if judge is not None:
            js = judge.evaluate(
                query=qtext,
                answer=str(ans.get("answer") or ""),
                evidence=[str(x.get("text") or "") for x in list(ans.get("evidence_details") or []) if isinstance(x, dict)],
                task=str(query_obj.task),
                ground_truth=str(q.get("ground_truth") or ""),
            )
            metrics.update({k: float(v) for k, v in js.to_dict().items() if isinstance(v, (int, float))})

        all_metrics.append(metrics)
        log(f"{query_obj.query_id} j_overall={metrics.get('j_overall', 0.0)} support_recall={metrics.get('support_recall', 0.0)}")

    agg = aggregate_metrics(all_metrics)
    print(json.dumps(agg, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
