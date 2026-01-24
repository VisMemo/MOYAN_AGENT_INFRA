import asyncio
import json
import os
import sys
import time
import re
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[3]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from modules.memory.api.server import create_service
from modules.memory.session_write import session_write
from modules.memory.retrieval import retrieval

# Reuse LoCoMo parsing helpers from e2e_http_benchmark
from benchmark.scripts.e2e_http_benchmark import (
    _load_locomo_sample,
    build_turns_for_session_write,
    load_locomo_queries,
)
CONFIG_DIR = ROOT / "modules" / "memory" / "config"

TENANT_ID = os.getenv("MEM_TENANT_ID", "abtest_local")
USER_TOKEN = os.getenv("MEM_USER_TOKEN", "u:abtest")
MEMORY_DOMAIN = os.getenv("MEM_MEMORY_DOMAIN", "dialog")

LOCOMO_INPUT = ROOT / "benchmark" / "data" / "locomo" / "raw" / "locomo10.json"
LOCOMO_QUERIES = ROOT / "benchmark" / "data" / "locomo" / "step1_events" / "conv-26" / "queries.jsonl"

SMOKE_SESSION_ID = "smoke_abtest"
BUG_SESSION_ID = "bug_abtest"
CONV26_SESSION_ID = "conv-26"

SMOKE_TURNS = [
    {"role": "user", "content": "I want to know the course price."},
    {"role": "assistant", "content": "The course fee is 8800 RMB, early-bird 7800 RMB."},
    {"role": "user", "content": "Is there a certificate?"},
    {"role": "assistant", "content": "Yes, you get a certificate after passing the exam."},
]

BUG_TURNS = [
    {"role": "user", "content": "I want to enroll in the course. What are the registration steps and required documents?"},
    {"role": "assistant", "content": "You need to submit the form, ID copy, transcript, and pay a deposit to reserve a seat."},
    {"role": "user", "content": "What is the tuition fee? Is there an early-bird discount?"},
    {"role": "assistant", "content": "The course fee is 8800 RMB, early-bird 7800 RMB."},
    {"role": "user", "content": "Do I get a certificate after completion?"},
    {"role": "assistant", "content": "Yes, you receive a certificate after passing the exam."},
]

KEYWORDS = ["fee", "tuition", "price", "早鸟", "学费", "费用", "价格", "RMB", "8800", "7800"]


def _keyword_hit(text: str) -> bool:
    if not text:
        return False
    low = text.lower()
    for k in KEYWORDS:
        if k.lower() in low:
            return True
    return False


def _ensure_abtest_profile(threshold: Optional[float]) -> Path:
    base = CONFIG_DIR / "memory.config.yaml"
    raw = base.read_text(encoding="utf-8")
    data = raw
    # naive replace of threshold line (single occurrence)
    if "threshold:" in data:
        lines = []
        replaced = False
        for line in data.splitlines():
            if line.strip().startswith("threshold:") and not replaced:
                val = "null" if threshold is None else str(threshold)
                lines.append("      threshold: " + val)
                replaced = True
            else:
                lines.append(line)
        data = "\n".join(lines)
    out = CONFIG_DIR / "memory.config.abtest.yaml"
    out.write_text(data, encoding="utf-8")
    os.environ["MEMORY_CONFIG_PROFILE"] = "abtest"
    return out


async def _ingest_session(svc, session_id: str, turns: List[Dict[str, Any]]) -> None:
    await session_write(
        svc,
        tenant_id=TENANT_ID,
        user_tokens=[USER_TOKEN],
        session_id=session_id,
        turns=turns,
        memory_domain=MEMORY_DOMAIN,
        llm_policy="require",
        extract=True,
        overwrite_existing=True,
    )


async def _ingest_conv26(svc) -> None:
    sample = _load_locomo_sample(LOCOMO_INPUT, CONV26_SESSION_ID)
    turns = build_turns_for_session_write(sample)
    await session_write(
        svc,
        tenant_id=TENANT_ID,
        user_tokens=[USER_TOKEN],
        session_id=CONV26_SESSION_ID,
        turns=turns,
        memory_domain=MEMORY_DOMAIN,
        llm_policy="require",
        extract=True,
        overwrite_existing=True,
    )


def _score_keywords(evidence_details: List[Dict[str, Any]]) -> Dict[str, bool]:
    texts = [str(e.get("text") or "") for e in evidence_details]
    hit1 = _keyword_hit(texts[0]) if texts else False
    hit3 = any(_keyword_hit(t) for t in texts[:3])
    hit5 = any(_keyword_hit(t) for t in texts[:5])
    return {"hit1": hit1, "hit3": hit3, "hit5": hit5}


def _score_gold_ids(evidence_ids: List[str], gold_ids: List[str]) -> Dict[str, bool]:
    gold = set([str(x) for x in gold_ids if x])
    if not gold:
        return {"hit1": False, "hit3": False, "hit5": False}
    hit1 = any(str(x) in gold for x in evidence_ids[:1])
    hit3 = any(str(x) in gold for x in evidence_ids[:3])
    hit5 = any(str(x) in gold for x in evidence_ids[:5])
    return {"hit1": hit1, "hit3": hit3, "hit5": hit5}


def _pollution_rate(evidence_ids: List[str], *, prefix: str) -> float:
    if not evidence_ids:
        return 0.0
    bad = 0
    for eid in evidence_ids:
        if not str(eid).startswith(prefix):
            bad += 1
    return bad / float(len(evidence_ids))


def _has_time_hint(q: str) -> bool:
    if not q:
        return False
    ql = q.lower()
    hints = [
        "yesterday", "today", "tomorrow", "last week", "last month", "last year",
        "this week", "this month", "this year", "next week", "next month", "next year",
        "上周", "上个月", "去年", "昨天", "今天", "明天", "下周", "下个月",
    ]
    if any(h in ql for h in hints):
        return True
    if re.search(r"\b(19|20)\d{2}\b", ql):
        return True
    if re.search(r"\b\d{1,2}/\d{1,2}/\d{2,4}\b", ql):
        return True
    if re.search(r"\b(on|in)\s+\w+\s+\d{1,2}\b", ql):
        return True
    return False


def _has_entity_hint(q: str) -> bool:
    if not q:
        return False
    if "character:" in q.lower() or "<character_" in q.lower():
        return True
    if re.search(r"\bface\d+\b", q, flags=re.I):
        return True
    # crude proper-noun detection
    return bool(re.search(r"\b[A-Z][a-z]{2,}\b", q))


def _agg(scores: List[Dict[str, bool]]) -> Dict[str, float]:
    n = len(scores) or 1
    return {
        "hit@1": sum(1 for s in scores if s["hit1"]) / n,
        "hit@3": sum(1 for s in scores if s["hit3"]) / n,
        "hit@5": sum(1 for s in scores if s["hit5"]) / n,
    }


def _metric_key(stats: Dict[str, float]) -> Tuple[float, float, float]:
    return (stats.get("hit@1", 0.0), stats.get("hit@3", 0.0), stats.get("hit@5", 0.0))


def _wrap_threshold(svc, threshold: Optional[float]):
    orig = svc.search

    async def _search(query: str, *, topk: int = 10, filters=None, expand_graph=True, graph_backend="memory", threshold=None, scope=None, graph_params=None):  # type: ignore[override]
        if threshold is None and filters is not None and getattr(filters, "threshold", None) is None:
            try:
                filters.threshold = threshold_override
            except Exception:
                pass
        return await orig(
            query,
            topk=topk,
            filters=filters,
            expand_graph=expand_graph,
            graph_backend=graph_backend,
            threshold=threshold,
            scope=scope,
            graph_params=graph_params,
        )

    threshold_override = threshold
    svc.search = _search
    return orig


def _reset_threshold(svc, orig):
    svc.search = orig


async def _run_queries(
    svc,
    *,
    queries: List[Dict[str, Any]],
    run_id: str,
    dialog_weights: Optional[Dict[str, float]] = None,
    graph_cap: int = 15,
    rrf_k: int = 60,
    threshold_override: Optional[float] = None,
    topk: int = 10,
) -> List[Dict[str, Any]]:
    orig = _wrap_threshold(svc, threshold_override) if threshold_override is not None else None
    out: List[Dict[str, Any]] = []
    for q in queries:
        res = await retrieval(
            svc,
            tenant_id=TENANT_ID,
            user_tokens=[USER_TOKEN],
            query=q["query"],
            strategy="dialog_v2",
            topk=topk,
            memory_domain=MEMORY_DOMAIN,
            run_id=run_id,
            debug=True,
            with_answer=False,
            graph_cap=graph_cap,
            rrf_k=rrf_k,
            dialog_v2_weights=dialog_weights,
        )
        out.append(res)
    if orig is not None:
        _reset_threshold(svc, orig)
    return out


async def _run_queries_gated(
    svc,
    *,
    queries: List[Dict[str, Any]],
    run_id: str,
    base_weights: Dict[str, float],
    base_graph_cap: int,
    gating_mode: str,
    rrf_k: int = 60,
    topk: int = 10,
) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for q in queries:
        qtext = q["query"]
        allow = True
        if gating_mode == "time_only":
            allow = _has_time_hint(qtext)
        elif gating_mode == "time_or_entity":
            allow = _has_time_hint(qtext) or _has_entity_hint(qtext)
        cap = base_graph_cap if allow else 0
        weights = dict(base_weights)
        if not allow:
            weights["event_vec"] = 0.0
        res = await retrieval(
            svc,
            tenant_id=TENANT_ID,
            user_tokens=[USER_TOKEN],
            query=qtext,
            strategy="dialog_v2",
            topk=topk,
            memory_domain=MEMORY_DOMAIN,
            run_id=run_id,
            debug=True,
            with_answer=False,
            graph_cap=cap,
            rrf_k=rrf_k,
            dialog_v2_weights=weights,
        )
        out.append(res)
    return out


async def main() -> None:
    t0 = time.time()
    # ensure abtest profile exists (baseline threshold = 0.1)
    _ensure_abtest_profile(0.1)

    svc = create_service()

    skip_ingest = str(os.getenv("ABTEST_SKIP_INGEST", "")).strip().lower() in ("1", "true", "yes")
    if skip_ingest:
        print("== ingest skipped (ABTEST_SKIP_INGEST=1) ==")
    else:
        print("== ingest smoke/bug/conv-26 ==")
        await _ingest_session(svc, SMOKE_SESSION_ID, SMOKE_TURNS)
        await _ingest_session(svc, BUG_SESSION_ID, BUG_TURNS)
        await _ingest_conv26(svc)

    smoke_queries = [{"name": "smoke_fee", "query": "How much is the course fee?"}]
    bug_queries = [{"name": "bug_fee", "query": "How much is the tuition fee?"}]

    print("== baseline smoke/bug ==")
    smoke_res = await _run_queries(svc, queries=smoke_queries, run_id=SMOKE_SESSION_ID, topk=10)
    bug_res = await _run_queries(svc, queries=bug_queries, run_id=BUG_SESSION_ID, topk=10)

    smoke_scores = [_score_keywords(r.get("evidence_details") or []) for r in smoke_res]
    bug_scores = [_score_keywords(r.get("evidence_details") or []) for r in bug_res]
    print("smoke_baseline", _agg(smoke_scores))
    print("bug_baseline", _agg(bug_scores))

    # conv-26 baseline
    queries = load_locomo_queries(LOCOMO_QUERIES)
    conv26_limit = int(os.getenv("ABTEST_CONV26_LIMIT", "0") or 0)
    if conv26_limit > 0:
        queries = queries[:conv26_limit]
    conv26_scores = []
    conv26_pollution = []
    for q in queries:
        res = await retrieval(
            svc,
            tenant_id=TENANT_ID,
            user_tokens=[USER_TOKEN],
            query=q.text,
            strategy="dialog_v2",
            topk=15,
            memory_domain=MEMORY_DOMAIN,
            run_id=CONV26_SESSION_ID,
            debug=False,
            with_answer=False,
        )
        ev_ids = res.get("evidence") or []
        conv26_scores.append(_score_gold_ids(ev_ids, q.evidence_ids))
        conv26_pollution.append(_pollution_rate(list(ev_ids), prefix="conv-26_"))
    print("conv26_baseline", _agg(conv26_scores), "pollution", sum(conv26_pollution) / len(conv26_pollution))

    skip_grid = str(os.getenv("ABTEST_SKIP_GRID", "")).strip().lower() in ("1", "true", "yes")
    if skip_grid:
        print("== grid search skipped (ABTEST_SKIP_GRID=1) ==")
        return

    # grid search on smoke + bug only
    thresholds = [None]
    graph_caps = [0, 3, 5, 8, 15]
    recency_weights = [0.2]
    presets = {
        "A_default": {"event_vec": 1.1, "vec": 1.0, "knowledge": 1.2},
        "B2_event_vec_low": {"event_vec": 0.6, "vec": 1.0, "knowledge": 1.0},
        "B3_event_vec_med": {"event_vec": 0.8, "vec": 1.0, "knowledge": 1.0},
        "B4_event_vec_hi": {"event_vec": 0.9, "vec": 1.0, "knowledge": 1.0},
    }

    best = None
    best_row = None
    all_rows: List[Dict[str, Any]] = []

    print("== grid search (smoke+bug+conv-26, event_vec routing ab) ==")
    for thr in thresholds:
        _ensure_abtest_profile(thr)
        # invalidate cached config
        try:
            svc._invalidate_cfg_cache()
        except Exception:
            pass
        for gcap in graph_caps:
            for rec in recency_weights:
                for name, preset in presets.items():
                    weights = dict(preset)
                    weights["recency"] = rec
                    smoke_res = await _run_queries(
                        svc,
                        queries=smoke_queries,
                        run_id=SMOKE_SESSION_ID,
                        dialog_weights=weights,
                        graph_cap=gcap,
                        rrf_k=60,
                        threshold_override=thr,
                        topk=10,
                    )
                    bug_res = await _run_queries(
                        svc,
                        queries=bug_queries,
                        run_id=BUG_SESSION_ID,
                        dialog_weights=weights,
                        graph_cap=gcap,
                        rrf_k=60,
                        threshold_override=thr,
                        topk=10,
                    )
                    smoke_scores = [_score_keywords(r.get("evidence_details") or []) for r in smoke_res]
                    bug_scores = [_score_keywords(r.get("evidence_details") or []) for r in bug_res]
                    stats = {
                        "smoke": _agg(smoke_scores),
                        "bug": _agg(bug_scores),
                    }

                    # conv-26 for this setting (sampled: use first 40 queries for speed)
                    conv26_scores = []
                    conv26_pollution = []
                    for q in queries[:40]:
                        res = await retrieval(
                            svc,
                            tenant_id=TENANT_ID,
                            user_tokens=[USER_TOKEN],
                            query=q.text,
                            strategy="dialog_v2",
                            topk=15,
                            memory_domain=MEMORY_DOMAIN,
                            run_id=CONV26_SESSION_ID,
                            debug=False,
                            with_answer=False,
                            graph_cap=gcap,
                            rrf_k=60,
                            dialog_v2_weights=weights,
                        )
                        ev_ids = res.get("evidence") or []
                        conv26_scores.append(_score_gold_ids(ev_ids, q.evidence_ids))
                        conv26_pollution.append(_pollution_rate(list(ev_ids), prefix="conv-26_"))
                    conv26_stats = _agg(conv26_scores)
                    conv26_poll = sum(conv26_pollution) / len(conv26_pollution)
                    # overall metric: prioritize hit@1 then hit@3 then hit@5 across both
                    total = {
                        "hit@1": (stats["smoke"]["hit@1"] + stats["bug"]["hit@1"]) / 2.0,
                        "hit@3": (stats["smoke"]["hit@3"] + stats["bug"]["hit@3"]) / 2.0,
                        "hit@5": (stats["smoke"]["hit@5"] + stats["bug"]["hit@5"]) / 2.0,
                    }
                    row = {
                        "threshold": thr,
                        "graph_cap": gcap,
                        "recency": rec,
                        "preset": name,
                        "weights": weights,
                        "total": total,
                        "smoke": stats["smoke"],
                        "bug": stats["bug"],
                        "conv26": conv26_stats,
                        "conv26_pollution": conv26_poll,
                    }
                    all_rows.append(row)
                    # prioritize conv-26 hit@1 then pollution (lower better), then smoke/bug hit@1
                    key = (
                        conv26_stats.get("hit@1", 0.0),
                        -conv26_poll,
                        total.get("hit@1", 0.0),
                    )
                    if best is None or key > best:
                        best = key
                        best_row = row
                    print("grid", row)

    print("== best ==")
    print(best_row)

    # conv-26 evaluation with best
    if best_row:
        _ensure_abtest_profile(best_row["threshold"])
        try:
            svc._invalidate_cfg_cache()
        except Exception:
            pass
        weights = dict(best_row["weights"] or {})
        conv26_scores = []
        conv26_pollution = []
        for q in queries:
            res = await retrieval(
                svc,
                tenant_id=TENANT_ID,
                user_tokens=[USER_TOKEN],
                query=q.text,
                strategy="dialog_v2",
                topk=15,
                memory_domain=MEMORY_DOMAIN,
                run_id=CONV26_SESSION_ID,
                debug=False,
                with_answer=False,
                graph_cap=int(best_row["graph_cap"]),
                rrf_k=60,
                dialog_v2_weights=weights,
            )
            ev_ids = res.get("evidence") or []
            conv26_scores.append(_score_gold_ids(ev_ids, q.evidence_ids))
            conv26_pollution.append(_pollution_rate(list(ev_ids), prefix="conv-26_"))
        print("conv26_best", _agg(conv26_scores), "pollution", sum(conv26_pollution) / len(conv26_pollution))

    # --- Fusion weights AB (weights + rrf_k + graph_cap) ---
    conv26_sample_n = 40
    fusion_presets = {
        "W_default": {"event_vec": 1.1, "vec": 1.0, "knowledge": 1.2, "recency": 0.2},
        "W_vec_up": {"event_vec": 0.4, "vec": 1.6, "knowledge": 1.0, "recency": 0.2},
        "W_k_up": {"event_vec": 0.4, "vec": 1.0, "knowledge": 1.6, "recency": 0.2},
        "W_vec_k": {"event_vec": 0.3, "vec": 1.4, "knowledge": 1.4, "recency": 0.2},
        "W_event_vec_zero": {"event_vec": 0.0, "vec": 1.2, "knowledge": 1.2, "recency": 0.2},
    }
    rrf_ks = [30, 60, 90]
    fusion_graph_caps = [0, 5]
    best_fusion = None
    best_fusion_row = None
    print("== fusion ab (weights + rrf_k + graph_cap) ==")
    for name, weights in fusion_presets.items():
        for rrf_k in rrf_ks:
            for gcap in fusion_graph_caps:
                smoke_res = await _run_queries(
                    svc,
                    queries=smoke_queries,
                    run_id=SMOKE_SESSION_ID,
                    dialog_weights=weights,
                    graph_cap=gcap,
                    rrf_k=rrf_k,
                    topk=10,
                )
                bug_res = await _run_queries(
                    svc,
                    queries=bug_queries,
                    run_id=BUG_SESSION_ID,
                    dialog_weights=weights,
                    graph_cap=gcap,
                    rrf_k=rrf_k,
                    topk=10,
                )
                smoke_scores = [_score_keywords(r.get("evidence_details") or []) for r in smoke_res]
                bug_scores = [_score_keywords(r.get("evidence_details") or []) for r in bug_res]
                stats = {
                    "smoke": _agg(smoke_scores),
                    "bug": _agg(bug_scores),
                }
                conv26_scores = []
                conv26_pollution = []
                for q in queries[:conv26_sample_n]:
                    res = await retrieval(
                        svc,
                        tenant_id=TENANT_ID,
                        user_tokens=[USER_TOKEN],
                        query=q.text,
                        strategy="dialog_v2",
                        topk=15,
                        memory_domain=MEMORY_DOMAIN,
                        run_id=CONV26_SESSION_ID,
                        debug=False,
                        with_answer=False,
                        graph_cap=gcap,
                        rrf_k=rrf_k,
                        dialog_v2_weights=weights,
                    )
                    ev_ids = res.get("evidence") or []
                    conv26_scores.append(_score_gold_ids(ev_ids, q.evidence_ids))
                    conv26_pollution.append(_pollution_rate(list(ev_ids), prefix="conv-26_"))
                conv26_stats = _agg(conv26_scores)
                conv26_poll = sum(conv26_pollution) / len(conv26_pollution)
                total = {
                    "hit@1": (stats["smoke"]["hit@1"] + stats["bug"]["hit@1"]) / 2.0,
                    "hit@3": (stats["smoke"]["hit@3"] + stats["bug"]["hit@3"]) / 2.0,
                    "hit@5": (stats["smoke"]["hit@5"] + stats["bug"]["hit@5"]) / 2.0,
                }
                row = {
                    "preset": name,
                    "weights": weights,
                    "rrf_k": rrf_k,
                    "graph_cap": gcap,
                    "smoke": stats["smoke"],
                    "bug": stats["bug"],
                    "conv26": conv26_stats,
                    "conv26_pollution": conv26_poll,
                    "total": total,
                }
                key = (
                    conv26_stats.get("hit@1", 0.0),
                    -conv26_poll,
                    total.get("hit@1", 0.0),
                )
                if best_fusion is None or key > best_fusion:
                    best_fusion = key
                    best_fusion_row = row
                print("fusion", row)

    print("== fusion best ==")
    print(best_fusion_row)

    # --- Graph gating AB ---
    gating_modes = ["none", "time_only", "time_or_entity"]
    base_weights = (best_fusion_row or {}).get("weights") or {"event_vec": 1.1, "vec": 1.0, "knowledge": 1.2, "recency": 0.2}
    base_graph_cap = int((best_fusion_row or {}).get("graph_cap") or 5)
    base_rrf_k = int((best_fusion_row or {}).get("rrf_k") or 60)
    print("== gating ab (graph on-demand) ==")
    for mode in gating_modes:
        smoke_res = await _run_queries_gated(
            svc,
            queries=smoke_queries,
            run_id=SMOKE_SESSION_ID,
            base_weights=base_weights,
            base_graph_cap=base_graph_cap,
            gating_mode=mode,
            rrf_k=base_rrf_k,
            topk=10,
        )
        bug_res = await _run_queries_gated(
            svc,
            queries=bug_queries,
            run_id=BUG_SESSION_ID,
            base_weights=base_weights,
            base_graph_cap=base_graph_cap,
            gating_mode=mode,
            rrf_k=base_rrf_k,
            topk=10,
        )
        smoke_scores = [_score_keywords(r.get("evidence_details") or []) for r in smoke_res]
        bug_scores = [_score_keywords(r.get("evidence_details") or []) for r in bug_res]
        stats = {
            "smoke": _agg(smoke_scores),
            "bug": _agg(bug_scores),
        }
        conv26_scores = []
        conv26_pollution = []
        for q in queries[:conv26_sample_n]:
            # gate per-query
            qtext = q.text
            allow = True
            if mode == "time_only":
                allow = _has_time_hint(qtext)
            elif mode == "time_or_entity":
                allow = _has_time_hint(qtext) or _has_entity_hint(qtext)
            cap = base_graph_cap if allow else 0
            weights = dict(base_weights)
            if not allow:
                weights["event_vec"] = 0.0
            res = await retrieval(
                svc,
                tenant_id=TENANT_ID,
                user_tokens=[USER_TOKEN],
                query=qtext,
                strategy="dialog_v2",
                topk=15,
                memory_domain=MEMORY_DOMAIN,
                run_id=CONV26_SESSION_ID,
                debug=False,
                with_answer=False,
                graph_cap=cap,
                rrf_k=base_rrf_k,
                dialog_v2_weights=weights,
            )
            ev_ids = res.get("evidence") or []
            conv26_scores.append(_score_gold_ids(ev_ids, q.evidence_ids))
            conv26_pollution.append(_pollution_rate(list(ev_ids), prefix="conv-26_"))
        conv26_stats = _agg(conv26_scores)
        conv26_poll = sum(conv26_pollution) / len(conv26_pollution)
        row = {
            "mode": mode,
            "smoke": stats["smoke"],
            "bug": stats["bug"],
            "conv26": conv26_stats,
            "conv26_pollution": conv26_poll,
        }
        print("gating", row)

    # cleanup profile file
    try:
        (CONFIG_DIR / "memory.config.abtest.yaml").unlink()
    except Exception:
        pass

    print(f"done in {time.time() - t0:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())
