from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
from datetime import timezone, datetime
import asyncio
import time
import hashlib

from modules.memory.contracts.memory_models import SearchFilters
from modules.memory.domain.dialog_tkg_vector_index_v1 import TKG_DIALOG_EVENT_INDEX_SOURCE_V1
from modules.memory.ports.memory_port import MemoryPort
import uuid
try:
    from modules.memory.contracts.usage_models import (
        UsageEvent, UsageSummary, TokenUsageDetail, EmbeddingUsage, LLMUsage
    )
    from modules.memory.application.llm_adapter import (
        set_llm_usage_hook, reset_llm_usage_hook
    )
    from modules.memory.application.embedding_adapter import (
        set_embedding_usage_hook, reset_embedding_usage_hook
    )
    _USAGE_AVAILABLE = True
except ImportError:
    _USAGE_AVAILABLE = False


def _hash_usage_event_id(prefix: str, seed: str) -> str:
    digest = hashlib.sha256(seed.encode()).hexdigest()[:32]
    return f"{prefix}_{digest}"


def _safe_int(value: Optional[int]) -> int:
    try:
        return int(value or 0)
    except Exception:
        return 0


def _build_usage_summary(
    *,
    llm_events: List[Dict[str, Any]],
    embedding_events: List["EmbeddingUsage"],
    billable: bool,
    include_details: bool,
) -> "UsageSummary":
    def _llm_total_tokens(e: Dict[str, Any]) -> int:
        total = _safe_int(e.get("total_tokens"))
        if total:
            return total
        return _safe_int(e.get("prompt_tokens")) + _safe_int(e.get("completion_tokens"))

    llm_prompt = sum(_safe_int(e.get("prompt_tokens")) for e in llm_events)
    llm_completion = sum(_safe_int(e.get("completion_tokens")) for e in llm_events)
    llm_total = sum(_llm_total_tokens(e) for e in llm_events)
    llm_cost = 0.0
    llm_cost_seen = False
    for e in llm_events:
        try:
            if e.get("cost_usd") is not None:
                llm_cost += float(e.get("cost_usd") or 0.0)
                llm_cost_seen = True
        except Exception:
            pass
    emb_total = sum(_safe_int(e.tokens) for e in embedding_events)
    emb_cost = 0.0
    emb_cost_seen = False
    for e in embedding_events:
        try:
            if e.cost_usd is not None:
                emb_cost += float(e.cost_usd or 0.0)
                emb_cost_seen = True
        except Exception:
            pass
    total_prompt = llm_prompt + emb_total
    total_completion = llm_completion
    total_tokens = llm_total + emb_total
    total_cost = (llm_cost if llm_cost_seen else 0.0) + (emb_cost if emb_cost_seen else 0.0)
    total_cost_seen = llm_cost_seen or emb_cost_seen
    details = None
    if include_details:
        details = {
            "llm": [dict(e) for e in llm_events],
            "embedding": [e.model_dump() for e in embedding_events],
        }
    return UsageSummary(
        total=TokenUsageDetail(
            prompt_tokens=total_prompt,
            completion_tokens=total_completion,
            total_tokens=total_tokens,
            cost_usd=(total_cost if total_cost_seen else None),
        ),
        llm=TokenUsageDetail(
            prompt_tokens=llm_prompt,
            completion_tokens=llm_completion,
            total_tokens=llm_total,
            cost_usd=(llm_cost if llm_cost_seen else None),
        ),
        embedding=TokenUsageDetail(
            prompt_tokens=emb_total,
            completion_tokens=0,
            total_tokens=emb_total,
            cost_usd=(emb_cost if emb_cost_seen else None),
        ),
        billable=bool(billable),
        details=details,
    )


def _normalize_user_tokens(user_tokens: Sequence[str], tenant_id: str = None) -> List[str]:
    """
    Normalize and validate user_tokens.

    In SaaS mode, isolation is guaranteed by tenant_id derived from the API key.
    We therefore treat user_tokens as optional and derive a stable value from
    tenant_id when the caller does not provide explicit tokens.

    Self-hosted deployments may still choose to supply explicit user_tokens to
    implement per-user isolation within a tenant; in that case we simply
    normalize the provided values.
    """
    out = [str(x).strip() for x in (user_tokens or []) if str(x).strip()]
    if not out and tenant_id:
        out = [f"u:{tenant_id}"]
    if not out:
        raise ValueError("user_tokens must be non-empty")
    return list(sorted(dict.fromkeys(out)))


def _extract_fact_hits_v2(hits) -> List[Dict[str, Any]]:
    """Match benchmark/adapters/moyan_memory_qa_adapter.py::_extract_fact_hits_v2 behavior."""
    results: List[Dict[str, Any]] = []
    for hit in hits or []:
        entry = hit.entry
        meta = dict(entry.metadata or {})
        contents = list(entry.contents or [])

        turn_ids = meta.get("source_turn_ids", []) or []
        sample_id = str(meta.get("source_sample_id") or "").strip()
        event_ids: List[str] = []
        for tid in turn_ids:
            normalized = str(tid).replace(":", "_")
            event_ids.append(f"{sample_id}_{normalized}" if sample_id else normalized)

        results.append(
            {
                "fact_id": hit.id,
                "event_ids": event_ids,
                "event_id": event_ids[0] if event_ids else None,
                "text": contents[0] if contents else "",
                "score": float(hit.score or 0.0),
                "source": "fact_search",
                "fact_type": meta.get("fact_type"),
                "sample_id": sample_id,
                "source_turn_ids": list(turn_ids),
            }
        )
    return results


def _extract_event_hits_v2(hits) -> List[Dict[str, Any]]:
    """Match benchmark/adapters/moyan_memory_qa_adapter.py::_extract_event_hits_v2 behavior."""
    results: List[Dict[str, Any]] = []
    for hit in hits or []:
        entry = hit.entry
        meta = dict(entry.metadata or {})
        contents = list(entry.contents or [])

        eid = meta.get("event_id") or meta.get("dia_id") or hit.id
        results.append(
            {
                "event_id": eid,
                "event_ids": [eid] if eid else [],
                "text": contents[0] if contents else "",
                "score": float(hit.score or 0.0),
                "source": "event_search",
            }
        )
    return results


_DIALOG_V2_DEFAULT_WEIGHTS: Dict[str, float] = {
    "event_vec": 0.6,
    "vec": 0.6,
    # Temporary tuned default. Keep hardcoded until the larger benchmark sweep
    # settles and we promote a config-driven version.
    "knowledge": 0.6,
    "entity": 0.3,
    "time": 0.3,
    "recency": 0.35,
    "signal": 0.0,
    "multi": 0.03,
}


def _parse_time_window(
    query: str,
    *,
    time_hints: Optional[Dict[str, Any]] = None,
    tz: Optional[timezone] = None,
) -> tuple[Optional[str], Optional[str], Optional[str]]:
    """Best-effort time window parsing. Returns (start_iso, end_iso, reason)."""
    if tz is None:
        tz = timezone.utc
    if isinstance(time_hints, dict):
        start_iso = time_hints.get("start_iso")
        end_iso = time_hints.get("end_iso")
        if start_iso or end_iso:
            return (str(start_iso) if start_iso else None, str(end_iso) if end_iso else None, "time_hints")

    q = str(query or "")
    if not q:
        return (None, None, "empty_query")

    # Simple date patterns: YYYY-MM-DD or YYYY/MM/DD
    import re
    from datetime import datetime, timedelta

    dates = re.findall(r"(\d{4})[/-](\d{1,2})[/-](\d{1,2})", q)
    if dates:
        def _to_dt(parts: tuple[str, str, str]) -> datetime:
            y, m, d = (int(parts[0]), int(parts[1]), int(parts[2]))
            return datetime(y, m, d, tzinfo=tz)

        dts = [_to_dt(p) for p in dates]
        dts.sort()
        if len(dts) >= 2:
            start = dts[0]
            end = dts[-1] + timedelta(hours=23, minutes=59, seconds=59)
        else:
            start = dts[0]
            end = dts[0] + timedelta(hours=23, minutes=59, seconds=59)
        return (start.isoformat(), end.isoformat(), "date_literal")

    now = datetime.now(tz=tz)
    q_lower = q.lower()
    if "today" in q_lower or "今天" in q:
        start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(hours=23, minutes=59, seconds=59)
        return (start.isoformat(), end.isoformat(), "today")
    if "yesterday" in q_lower or "昨天" in q:
        start = (now - timedelta(days=1)).replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(hours=23, minutes=59, seconds=59)
        return (start.isoformat(), end.isoformat(), "yesterday")
    if "前天" in q:
        start = (now - timedelta(days=2)).replace(hour=0, minute=0, second=0, microsecond=0)
        end = start + timedelta(hours=23, minutes=59, seconds=59)
        return (start.isoformat(), end.isoformat(), "day_before_yesterday")
    if "last week" in q_lower or "上周" in q or "最近一周" in q:
        start = (now - timedelta(days=7)).replace(hour=0, minute=0, second=0, microsecond=0)
        end = now
        return (start.isoformat(), end.isoformat(), "last_week")
    if "last month" in q_lower or "上个月" in q or "最近一月" in q:
        start = (now - timedelta(days=30)).replace(hour=0, minute=0, second=0, microsecond=0)
        end = now
        return (start.isoformat(), end.isoformat(), "last_month")

    return (None, None, "no_time_hint")


def _recency_score_from_iso(ts_iso: Optional[str]) -> float:
    if not ts_iso:
        return 0.0
    try:
        from datetime import datetime, timezone
        ts = datetime.fromisoformat(str(ts_iso))
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=timezone.utc)
        age_s = max(0.0, (datetime.now(timezone.utc) - ts).total_seconds())
        half_life = 24 * 3600.0
        return 0.5 ** (age_s / half_life)
    except Exception:
        return 0.0


async def retrieval(
    store: MemoryPort,
    *,
    tenant_id: str,
    user_tokens: Sequence[str],
    query: str,
    strategy: str = "dialog_v2",
    topk: int = 30,
    memory_domain: str = "dialog",
    user_match: str = "all",
    run_id: Optional[str] = None,
    debug: bool = False,
    with_answer: bool = False,
    task: str = "GENERAL",
    llm_policy: str = "best_effort",
    qa_generate: Optional[Callable[[str, str], str]] = None,
    rerank: Optional[Dict[str, Any]] = None,
    rerank_generate: Optional[Callable[[str, str], str]] = None,
    backend: str = "tkg",  # memory | tkg (tkg-first, with memory fallback when index is absent)
    tkg_explain: bool = True,
    tkg_explain_topn: int = 5,
    candidate_k: int = 50,
    seed_topn: int = 15,
    e_vec_oversample: int = 3,
    graph_cap: int = 5,
    rrf_k: int = 90,
    qa_evidence_cap_l2: int = 12,
    qa_evidence_cap_l4: int = 12,
    enable_entity_route: bool = True,
    enable_time_route: bool = True,
    entity_hints: Optional[Sequence[str]] = None,
    time_hints: Optional[Dict[str, Any]] = None,
    dialog_v2_weights: Optional[Dict[str, float]] = None,
    request_id: Optional[str] = None,
    trace_id: Optional[str] = None,
    byok_route: Optional[str] = None,
) -> Dict[str, Any]:
    """High-level retrieval orchestration.

    Strategies:
    - `dialog_v1`: benchmark-aligned fixed 3-way search + fusion
    - `dialog_v2`: Event-first parallel recall (event_vec + utterance index + entity/time routes) with dynamic fill
    """
    total_start = time.perf_counter()
    strategy_norm = str(strategy or "").strip().lower()
    if strategy_norm not in ("dialog_v1", "dialog_v2"):
        raise ValueError(f"unsupported strategy: {strategy}")
    backend_norm = str(backend or "memory").strip().lower()
    if backend_norm not in ("memory", "tkg"):
        raise ValueError(f"unsupported backend: {backend}")
    q = str(query or "").strip()
    if not q:
        raise ValueError("query is required")

    user_tokens_norm = _normalize_user_tokens(user_tokens, tenant_id=str(tenant_id))
    user_match_norm = "all" if str(user_match or "all").lower() != "any" else "any"

    executed_calls: List[Dict[str, Any]] = []
    llm_events: List[Dict[str, Any]] = []
    embedding_events: List["EmbeddingUsage"] = []
    usage_wal = getattr(store, "usage_wal", None)
    llm_hook_token = None
    emb_hook_token = None
    if _USAGE_AVAILABLE:
        try:
            llm_hook_token = set_llm_usage_hook(lambda payload: llm_events.append(dict(payload)))
            emb_hook_token = set_embedding_usage_hook(lambda usage: embedding_events.append(usage))
        except Exception:
            llm_hook_token = None
            emb_hook_token = None

    result: Dict[str, Any]
    try:
        if strategy_norm == "dialog_v2":
            result = await _retrieval_dialog_v2(
                store=store,
                tenant_id=str(tenant_id),
                user_tokens_norm=list(user_tokens_norm),
                user_match_norm=str(user_match_norm),
                query=q,
                topk=int(topk),
                memory_domain=str(memory_domain),
                run_id=(str(run_id) if run_id else None),
                debug=bool(debug),
                with_answer=bool(with_answer),
                task=str(task or "GENERAL"),
                llm_policy=str(llm_policy or "best_effort"),
                qa_generate=qa_generate,
                tkg_explain=bool(tkg_explain),
                candidate_k=int(candidate_k),
                seed_topn=int(seed_topn),
                e_vec_oversample=int(e_vec_oversample),
                graph_cap=int(graph_cap),
                rrf_k=int(rrf_k),
                qa_evidence_cap_l2=int(qa_evidence_cap_l2),
                qa_evidence_cap_l4=int(qa_evidence_cap_l4),
                enable_entity_route=bool(enable_entity_route),
                enable_time_route=bool(enable_time_route),
                entity_hints=list(entity_hints) if entity_hints else None,
                time_hints=dict(time_hints) if isinstance(time_hints, dict) else None,
                dialog_v2_weights=dict(dialog_v2_weights) if isinstance(dialog_v2_weights, dict) else None,
            )
        else:
            result = await _retrieval_dialog_v1(
                store=store,
                tenant_id=str(tenant_id),
                user_tokens_norm=list(user_tokens_norm),
                user_match_norm=str(user_match_norm),
                query=q,
                topk=int(topk),
                memory_domain=str(memory_domain),
                run_id=(str(run_id) if run_id else None),
                debug=bool(debug),
                with_answer=bool(with_answer),
                task=str(task or "GENERAL"),
                llm_policy=str(llm_policy or "best_effort"),
                qa_generate=qa_generate,
                rerank=rerank,
                rerank_generate=rerank_generate,
                backend=backend,
                tkg_explain=bool(tkg_explain),
                tkg_explain_topn=int(tkg_explain_topn),
                time_hints=dict(time_hints) if isinstance(time_hints, dict) else None,
                qa_evidence_cap_l2=int(qa_evidence_cap_l2),
                qa_evidence_cap_l4=int(qa_evidence_cap_l4),
            )
    finally:
        if _USAGE_AVAILABLE:
            if llm_hook_token is not None:
                try:
                    reset_llm_usage_hook(llm_hook_token)
                except Exception:
                    pass
            if emb_hook_token is not None:
                try:
                    reset_embedding_usage_hook(emb_hook_token)
                except Exception:
                    pass

    if _USAGE_AVAILABLE:
        billable = str(byok_route or "").strip().lower() != "byok"
        summary = _build_usage_summary(
            llm_events=llm_events,
            embedding_events=embedding_events,
            billable=billable,
            include_details=bool(debug),
        )
        try:
            result["usage"] = summary.model_dump()
        except Exception:
            result["usage"] = summary.dict()

        if usage_wal is not None:
            try:
                for idx, emb in enumerate(embedding_events):
                    seed = f"{tenant_id}|{request_id or run_id or ''}|embedding|{idx}"
                    evt = UsageEvent(
                        event_id=_hash_usage_event_id("embed", seed),
                        event_type="embedding",
                        tenant_id=str(tenant_id),
                        api_key_id=None,
                        request_id=str(request_id) if request_id else None,
                        trace_id=str(trace_id) if trace_id else None,
                        session_id=str(run_id) if run_id else None,
                        stage="retrieval",
                        source="retrieval",
                        call_index=idx,
                        provider=str(emb.provider),
                        model=str(emb.model),
                        billable=billable,
                        byok=not billable,
                        usage=TokenUsageDetail(
                            prompt_tokens=int(emb.tokens),
                            completion_tokens=0,
                            total_tokens=int(emb.tokens),
                            cost_usd=emb.cost_usd,
                        ),
                        status="ok",
                        meta={
                            "currency": emb.currency,
                            "source": emb.source,
                        },
                    )
                    usage_wal.append(evt.model_dump())
                for idx, payload in enumerate(llm_events):
                    call_index = payload.get("call_index")
                    try:
                        call_index_int = int(call_index) if call_index is not None else idx
                    except Exception:
                        call_index_int = idx
                    api_key_id = str(payload.get("api_key_id") or "").strip() or None
                    byok_route_payload = str(payload.get("byok_route") or "").strip()
                    byok_payload = byok_route_payload == "byok"
                    anchor = payload.get("request_id") or request_id or run_id or ""
                    seed = f"{tenant_id}|{api_key_id or ''}|{anchor}|{payload.get('stage') or ''}|{call_index_int}"
                    prompt_tokens = _safe_int(payload.get("prompt_tokens"))
                    completion_tokens = _safe_int(payload.get("completion_tokens"))
                    total_tokens = _safe_int(payload.get("total_tokens"))
                    if total_tokens == 0:
                        total_tokens = prompt_tokens + completion_tokens
                    evt = UsageEvent(
                        event_id=_hash_usage_event_id("llm", seed),
                        event_type="llm",
                        tenant_id=str(tenant_id),
                        api_key_id=api_key_id,
                        request_id=str(payload.get("request_id") or request_id or "") or None,
                        trace_id=str(trace_id) if trace_id else None,
                        session_id=str(run_id) if run_id else None,
                        stage=str(payload.get("stage") or "").strip() or None,
                        source=str(payload.get("source") or "").strip() or None,
                        call_index=call_index_int,
                        provider=str(payload.get("provider") or "unknown"),
                        model=str(payload.get("model") or "unknown"),
                        billable=not byok_payload,
                        byok=byok_payload,
                        usage=TokenUsageDetail(
                            prompt_tokens=prompt_tokens,
                            completion_tokens=completion_tokens,
                            total_tokens=total_tokens,
                            cost_usd=(float(payload.get("cost_usd")) if payload.get("cost_usd") is not None else None),
                        ),
                        status=str(payload.get("status") or "ok"),
                        error_code=(str(payload.get("error_code") or "").strip() or None),
                        error_detail=(str(payload.get("error_detail") or "").strip() or None),
                        meta={
                            "tokens_missing": bool(payload.get("tokens_missing")),
                            "byok_route": byok_route_payload or None,
                            "resolver_status": payload.get("resolver_status"),
                            "generation_id": payload.get("generation_id"),
                        },
                    )
                    usage_wal.append(evt.model_dump())
            except Exception:
                pass

    return result

    # 1) Fact Search
    facts: List[Dict[str, Any]] = []
    fact_error: str | None = None
    fact_start = time.perf_counter()
    try:
        f = SearchFilters(
            tenant_id=str(tenant_id),
            user_id=list(user_tokens_norm),
            user_match=user_match_norm,  # type: ignore[arg-type]
            memory_domain=str(memory_domain),
            run_id=(str(run_id) if run_id else None),
            modality=["text"],
            memory_type=["semantic"],
            source=["locomo_text_pipeline"],
        )
        res = await store.search(q, topk=int(topk), filters=f, expand_graph=False)
        facts = _extract_fact_hits_v2(res.hits)
    except Exception as exc:
        facts = []
        fact_error = f"{type(exc).__name__}: {str(exc)[:160]}"
    fact_latency_ms = (time.perf_counter() - fact_start) * 1000
    executed_calls.append(
        {"api": "fact_search", "count": len(facts), "latency_ms": fact_latency_ms, **({"error": fact_error} if fact_error else {})}
    )

    # 2) Event Search (tkg-first, with fallback to legacy episodic search when index is absent)
    events: List[Dict[str, Any]] = []
    event_error: str | None = None
    event_start = time.perf_counter()
    effective_backend = backend_norm
    try:
        if backend_norm == "tkg":
            f_ev = SearchFilters(
                tenant_id=str(tenant_id),
                user_id=list(user_tokens_norm),
                user_match=user_match_norm,  # type: ignore[arg-type]
                memory_domain=str(memory_domain),
                run_id=(str(run_id) if run_id else None),
                modality=["text"],
                memory_type=["semantic"],
                source=["tkg_dialog_utterance_index_v1"],
            )
            res_ev = await store.search(q, topk=int(topk), filters=f_ev, expand_graph=False)
            events = []
            for hit in res_ev.hits:
                md = dict(hit.entry.metadata or {})
                ev_id = str(md.get("tkg_event_id") or "").strip()
                if not ev_id:
                    continue
                contents = list(hit.entry.contents or [])
                events.append(
                    {
                        "event_id": ev_id,
                        "event_ids": [ev_id],
                        "text": contents[0] if contents else "",
                        "score": float(hit.score or 0.0),
                        "source": "event_search",
                        "tkg_utterance_id": md.get("tkg_utterance_id"),
                    }
                )
        else:
            f_ev = SearchFilters(
                tenant_id=str(tenant_id),
                user_id=list(user_tokens_norm),
                user_match=user_match_norm,  # type: ignore[arg-type]
                memory_domain=str(memory_domain),
                run_id=(str(run_id) if run_id else None),
                modality=["text"],
                memory_type=["episodic"],
            )
            res_ev = await store.search(q, topk=int(topk), filters=f_ev, expand_graph=True)
            events = _extract_event_hits_v2(res_ev.hits)
    except Exception as exc:
        events = []
        event_error = f"{type(exc).__name__}: {str(exc)[:160]}"
    event_latency_ms = (time.perf_counter() - event_start) * 1000
    executed_calls.append(
        {
            "api": ("utterance_search_tkg" if backend_norm == "tkg" else "event_search"),
            "count": len(events),
            "latency_ms": event_latency_ms,
            **({"error": event_error} if event_error else {}),
        }
    )

    # If tkg backend has no usable hits, fall back to legacy episodic search to avoid breaking userspace.
    if backend_norm == "tkg" and not events:
        effective_backend = "memory"
        fb_error: str | None = None
        fb_start = time.perf_counter()
        try:
            f_fb = SearchFilters(
                tenant_id=str(tenant_id),
                user_id=list(user_tokens_norm),
                user_match=user_match_norm,  # type: ignore[arg-type]
                memory_domain=str(memory_domain),
                run_id=(str(run_id) if run_id else None),
                modality=["text"],
                memory_type=["episodic"],
            )
            res_fb = await store.search(q, topk=int(topk), filters=f_fb, expand_graph=True)
            events = _extract_event_hits_v2(res_fb.hits)
        except Exception as exc:
            events = []
            fb_error = f"{type(exc).__name__}: {str(exc)[:160]}"
        fb_latency_ms = (time.perf_counter() - fb_start) * 1000
        executed_calls.append(
            {"api": "event_search_fallback_memory", "count": len(events), "latency_ms": fb_latency_ms, **({"error": fb_error} if fb_error else {})}
        )

    # If effective backend is TKG, remap fact event_ids to TKG event ids (turn-index based).
    if effective_backend == "tkg" and facts:
        from modules.memory.domain.dialog_text_pipeline_v1 import generate_uuid

        def _turn_index_from_source_turn_id(v: object) -> Optional[int]:
            if v is None:
                return None
            if isinstance(v, int):
                return int(v) if v > 0 else None
            s = str(v).strip()
            if not s:
                return None
            if ":" in s:
                try:
                    n = int(s.split(":")[-1])
                    return n if n > 0 else None
                except Exception:
                    return None
            if "_" in s:
                try:
                    n = int(s.split("_")[-1])
                    return n if n > 0 else None
                except Exception:
                    return None
            try:
                n = int(s)
                return n if n > 0 else None
            except Exception:
                return None

        for f in facts:
            sample_id = str(f.get("sample_id") or "").strip()
            if not sample_id:
                continue
            legacy_ids = list(f.get("event_ids") or [])
            src_turn_ids = list(f.get("source_turn_ids") or [])
            tkg_event_ids: List[str] = []
            for stid in src_turn_ids:
                turn_i = _turn_index_from_source_turn_id(stid)
                if turn_i is None:
                    continue
                tkg_event_ids.append(generate_uuid("tkg.dialog.event", f"{tenant_id}|{sample_id}|{turn_i}"))
            if tkg_event_ids:
                f["_legacy_event_ids"] = legacy_ids
                f["event_ids"] = tkg_event_ids
                f["event_id"] = tkg_event_ids[0]

    # 3) Trace References (no extra search)
    refs: List[Dict[str, Any]] = []
    trace_start = time.perf_counter()
    seen_refs: set[str] = set()
    for f in facts:
        for eid in f.get("event_ids", []) or []:
            if eid and eid not in seen_refs:
                refs.append(
                    {
                        "event_ids": [eid],
                        "event_id": eid,
                        "fact_id": f.get("fact_id", ""),
                        "fact_type": f.get("fact_type"),
                        "text": f.get("text", ""),
                        "score": float(f.get("score", 0.0)) * 0.9,
                        "source": "reference_trace",
                    }
                )
                seen_refs.add(eid)
    trace_latency_ms = (time.perf_counter() - trace_start) * 1000
    executed_calls.append({"api": "trace_references", "count": len(refs), "latency_ms": trace_latency_ms})

    # 4) Fusion (fixed weights like benchmark)
    source_boost = {"fact_search": 2.0, "reference_trace": 1.8, "event_search": 1.0}
    all_hits: List[Dict[str, Any]] = []
    for item in facts:
        item["_final_score"] = float(item.get("score") or 0.0) * source_boost["fact_search"]
        all_hits.append(item)
    for item in refs:
        item["_final_score"] = float(item.get("score") or 0.0) * source_boost["reference_trace"]
        all_hits.append(item)
    for item in events:
        item["_final_score"] = float(item.get("score") or 0.0) * source_boost["event_search"]
        all_hits.append(item)

    all_hits.sort(key=lambda x: float(x.get("_final_score", 0.0)), reverse=True)

    deduped: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    for hit in all_hits:
        eid = hit.get("event_id")
        fid = hit.get("fact_id")
        key = f"event:{eid}" if eid else f"fact:{fid}"
        if key and key not in seen_ids:
            deduped.append(hit)
            seen_ids.add(key)

    retrieval_latency_ms = (time.perf_counter() - total_start) * 1000
    evidence_items: List[Dict[str, Any]] = list(deduped)

    # 4.2) Optional TKG explain enrichment (does not change benchmark prompt fields by default).
    # We only attach explain payload under a separate key so QA prompt stays benchmark-aligned (ts=None).
    if backend_norm == "tkg" and effective_backend == "tkg" and tkg_explain and evidence_items:
        explain_fn = getattr(store, "graph_explain_event_evidence", None)
        if callable(explain_fn):
            topn = max(0, min(int(tkg_explain_topn), len(evidence_items)))
            started = time.perf_counter()
            enriched = 0
            for item in evidence_items[:topn]:
                eid = str(item.get("event_id") or "").strip()
                if not eid:
                    continue
                try:
                    ex = await explain_fn(tenant_id=str(tenant_id), event_id=eid)
                except Exception:
                    continue
                item["tkg_explain"] = ex
                enriched += 1
            executed_calls.append(
                {
                    "api": "tkg_explain_event_evidence",
                    "count": int(enriched),
                    "latency_ms": (time.perf_counter() - started) * 1000,
                }
            )

    # 4.5) Optional rerank (benchmark-aligned)
    rerank_latency_ms = 0.0
    rerank_cfg = rerank if isinstance(rerank, dict) else {}
    rerank_enabled = bool(rerank_cfg.get("enabled", False))
    if rerank_enabled and evidence_items:
        from modules.memory.application.rerank_dialog_v1 import (
            EvidenceType,
            RerankConfig,
            RetrievalCandidate,
            build_llm_client_from_fn,
            create_rerank_service,
        )

        original_top_n = int(rerank_cfg.get("top_n", min(int(topk), 20)) or min(int(topk), 20))
        original_top_n = max(1, min(int(topk), original_top_n))
        rerank_pool_size = int(rerank_cfg.get("rerank_pool_size", 30) or 30)
        pool_size = max(int(original_top_n), int(rerank_pool_size))

        candidates_raw = evidence_items[:pool_size]
        candidates: List[RetrievalCandidate] = []
        for e in candidates_raw:
            candidates.append(
                RetrievalCandidate(
                    query_text=q,
                    evidence_text=str(e.get("text") or ""),
                    evidence_type=EvidenceType.from_source(str(e.get("source") or "")),
                    event_id=str(e.get("event_id") or ""),
                    base_score=float(e.get("_final_score") or e.get("score") or 0.0),
                    fact_id=(str(e.get("fact_id")) if e.get("fact_id") else None),
                    timestamp=(str(e.get("timestamp")) if e.get("timestamp") else None),
                    importance=str(e.get("importance") or "medium"),
                    metadata=dict(e),
                )
            )

        llm_client = None
        if str(rerank_cfg.get("model", "noop")) == "llm":
            if rerank_generate is not None:
                llm_client = build_llm_client_from_fn(rerank_generate)
            else:
                try:
                    from modules.memory.application.llm_adapter import build_llm_from_env

                    adapter = build_llm_from_env()
                except Exception:
                    adapter = None

                if adapter is not None:
                    def _gen(system_prompt: str, user_prompt: str) -> str:
                        return adapter.generate(
                            [
                                {"role": "system", "content": system_prompt},
                                {"role": "user", "content": user_prompt},
                            ],
                            response_format={"type": "json_object"},
                        )

                    llm_client = build_llm_client_from_fn(_gen)

            if llm_client is None and str(llm_policy or "best_effort").lower() == "require":
                raise RuntimeError("Rerank LLM is not configured (llm_policy=require).")

        call_cfg = RerankConfig(
            enabled=True,
            model=str(rerank_cfg.get("model", "noop")),
            top_n=int(pool_size),
            weight_base=float(rerank_cfg.get("weight_base", 0.4)),
            weight_rerank=float(rerank_cfg.get("weight_rerank", 0.5)),
            weight_type=float(rerank_cfg.get("weight_type", 0.1)),
            type_bias=dict(rerank_cfg.get("type_bias") or RerankConfig.default().type_bias),
        )
        service = create_rerank_service(call_cfg, llm_client=llm_client)

        rerank_start = time.perf_counter()
        results = service.rerank(q, candidates)
        rerank_latency_ms = (time.perf_counter() - rerank_start) * 1000

        reranked: List[Dict[str, Any]] = []
        for r in results:
            item = dict(r.candidate.metadata)
            item["_rerank_score"] = float(r.rerank_score)
            item["_final_score"] = float(r.final_score)
            item["_rank"] = int(r.rank)
            reranked.append(item)

        evidence_items = reranked[:original_top_n]
        executed_calls.append(
            {
                "api": "rerank",
                "before": len(candidates),
                "after": len(evidence_items),
                "latency_ms": rerank_latency_ms,
                "model": str(rerank_cfg.get("model", "noop")),
            }
        )

    evidence_ids = [h.get("event_id") for h in evidence_items if h.get("event_id")]
    out: Dict[str, Any] = {
        "strategy": "dialog_v1",
        "query": q,
        "evidence": evidence_ids[: int(topk)],
        "evidence_details": evidence_items[: int(topk)],
    }

    qa_latency_ms = 0.0
    if with_answer:
        answer_text = ""
        try:
            from modules.memory.application.qa_dialog_v1 import QA_SYSTEM_PROMPT_GENERAL, build_qa_user_prompt
            from modules.memory.application.qa_longmemeval import (
                build_longmemeval_prompts,
                extract_question_date_from_time_hints,
                should_use_longmemeval_prompt,
            )
        except Exception as exc:
            raise RuntimeError(f"qa_prompt_import_failed: {exc}") from exc

        if qa_generate is None:
            try:
                from modules.memory.application.llm_adapter import build_llm_from_config, build_llm_from_env
                
                # Try config-based QA LLM first (preferred)
                adapter = build_llm_from_config('qa')
                # Fallback to env-based if config doesn't provide one
                if adapter is None:
                    adapter = build_llm_from_env()
            except Exception:
                adapter = None

            if adapter is not None:
                def _gen(system_prompt: str, user_prompt: str) -> str:
                    return adapter.generate(
                        [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ]
                    )

                qa_generate = _gen


        if qa_generate is None and str(llm_policy or "best_effort").lower() == "require":
            raise RuntimeError("QA LLM is not configured (llm_policy=require).")

        qa_limit = int(topk)
        task_norm = str(task or "").upper()
        if task_norm == "L2":
            qa_limit = min(qa_limit, int(qa_evidence_cap_l2))
        elif task_norm == "L4":
            qa_limit = min(qa_limit, int(qa_evidence_cap_l4))
        evidence_for_qa = evidence_items[: int(qa_limit)]
        # Contract: when there is no evidence, we should return a stable
        # "insufficient information" answer even if a QA LLM is configured.
        # This keeps behavior predictable across environments (with/without LLM).
        if not evidence_for_qa:
            answer_text = "insufficient information"
        elif qa_generate is None:
            answer_text = "Unable to answer in dummy mode."
        else:
            question_date = extract_question_date_from_time_hints(time_hints)
            system_prompt = QA_SYSTEM_PROMPT_GENERAL
            if should_use_longmemeval_prompt(memory_domain=str(memory_domain), task=str(task or "")) and question_date:
                system_prompt, user_prompt = build_longmemeval_prompts(
                    question=q,
                    question_date=str(question_date),
                    evidence=list(evidence_for_qa),
                    task=str(task or ""),
                )
            else:
                user_prompt = build_qa_user_prompt(query=q, task=str(task or "GENERAL"), evidence=list(evidence_for_qa))
            qa_start = time.perf_counter()
            try:
                answer_text = str(await asyncio.to_thread(qa_generate, system_prompt, user_prompt)).strip()
            except Exception:
                answer_text = "Unable to generate answer due to an error."
            qa_latency_ms = (time.perf_counter() - qa_start) * 1000

        out["answer"] = answer_text

    if debug:
        plan = {
            "api": "search_3way",
            "features": {},
            "thought": "No planner, fixed 3-way search.",
            "latency_ms": retrieval_latency_ms,
            "retrieval_latency_ms": retrieval_latency_ms,
        }
        if rerank_enabled:
            plan["rerank_latency_ms"] = rerank_latency_ms
        if with_answer:
            total_latency_ms = (time.perf_counter() - total_start) * 1000
            plan["qa_latency_ms"] = qa_latency_ms
            plan["total_latency_ms"] = total_latency_ms

        out["debug"] = {
            "plan": plan,
            "executed_calls": executed_calls,
            "evidence_count": len(evidence_items[: int(topk)]),
        }
    return out


async def _retrieval_dialog_v1(
    *,
    store: MemoryPort,
    tenant_id: str,
    user_tokens_norm: List[str],
    user_match_norm: str,
    query: str,
    topk: int,
    memory_domain: str,
    run_id: Optional[str],
    debug: bool,
    with_answer: bool,
    task: str,
    llm_policy: str,
    qa_generate: Optional[Callable[[str, str], str]],
    rerank: Optional[Dict[str, Any]],
    rerank_generate: Optional[Callable[[str, str], str]],
    backend: str,
    tkg_explain: bool,
    tkg_explain_topn: int,
    time_hints: Optional[Dict[str, Any]],
    qa_evidence_cap_l2: int,
    qa_evidence_cap_l4: int,
) -> Dict[str, Any]:
    total_start = time.perf_counter()
    q = str(query or "").strip()
    if not q:
        raise ValueError("query is required")

    backend_norm = str(backend or "memory").strip().lower()
    if backend_norm not in ("memory", "tkg"):
        raise ValueError(f"unsupported backend: {backend}")

    executed_calls: List[Dict[str, Any]] = []

    # 1) Fact Search
    facts: List[Dict[str, Any]] = []
    fact_error: str | None = None
    fact_start = time.perf_counter()
    try:
        f = SearchFilters(
            tenant_id=str(tenant_id),
            user_id=list(user_tokens_norm),
            user_match=user_match_norm,  # type: ignore[arg-type]
            memory_domain=str(memory_domain),
            run_id=(str(run_id) if run_id else None),
            modality=["text"],
            memory_type=["semantic"],
            source=["locomo_text_pipeline"],
        )
        res = await store.search(q, topk=int(topk), filters=f, expand_graph=False)
        facts = _extract_fact_hits_v2(res.hits)
    except Exception as exc:
        facts = []
        fact_error = f"{type(exc).__name__}: {str(exc)[:160]}"
    fact_latency_ms = (time.perf_counter() - fact_start) * 1000
    executed_calls.append(
        {"api": "fact_search", "count": len(facts), "latency_ms": fact_latency_ms, **({"error": fact_error} if fact_error else {})}
    )

    # 2) Event Search (tkg-first, with fallback to legacy episodic search when index is absent)
    events: List[Dict[str, Any]] = []
    event_error: str | None = None
    event_start = time.perf_counter()
    effective_backend = backend_norm
    try:
        if backend_norm == "tkg":
            f_ev = SearchFilters(
                tenant_id=str(tenant_id),
                user_id=list(user_tokens_norm),
                user_match=user_match_norm,  # type: ignore[arg-type]
                memory_domain=str(memory_domain),
                run_id=(str(run_id) if run_id else None),
                modality=["text"],
                memory_type=["semantic"],
                source=["tkg_dialog_utterance_index_v1"],
            )
            res_ev = await store.search(q, topk=int(topk), filters=f_ev, expand_graph=False)
            events = []
            for hit in res_ev.hits:
                md = dict(hit.entry.metadata or {})
                ev_id = str(md.get("tkg_event_id") or "").strip()
                if not ev_id:
                    continue
                contents = list(hit.entry.contents or [])
                events.append(
                    {
                        "event_id": ev_id,
                        "event_ids": [ev_id],
                        "text": contents[0] if contents else "",
                        "score": float(hit.score or 0.0),
                        "source": "event_search",
                        "tkg_utterance_id": md.get("tkg_utterance_id"),
                    }
                )
        else:
            f_ev = SearchFilters(
                tenant_id=str(tenant_id),
                user_id=list(user_tokens_norm),
                user_match=user_match_norm,  # type: ignore[arg-type]
                memory_domain=str(memory_domain),
                run_id=(str(run_id) if run_id else None),
                modality=["text"],
                memory_type=["episodic"],
            )
            res_ev = await store.search(q, topk=int(topk), filters=f_ev, expand_graph=True)
            events = _extract_event_hits_v2(res_ev.hits)
    except Exception as exc:
        events = []
        event_error = f"{type(exc).__name__}: {str(exc)[:160]}"
    event_latency_ms = (time.perf_counter() - event_start) * 1000
    executed_calls.append(
        {
            "api": ("utterance_search_tkg" if backend_norm == "tkg" else "event_search"),
            "count": len(events),
            "latency_ms": event_latency_ms,
            **({"error": event_error} if event_error else {}),
        }
    )

    # If tkg backend has no usable hits, fall back to legacy episodic search to avoid breaking userspace.
    if backend_norm == "tkg" and not events:
        effective_backend = "memory"
        fb_error: str | None = None
        fb_start = time.perf_counter()
        try:
            f_fb = SearchFilters(
                tenant_id=str(tenant_id),
                user_id=list(user_tokens_norm),
                user_match=user_match_norm,  # type: ignore[arg-type]
                memory_domain=str(memory_domain),
                run_id=(str(run_id) if run_id else None),
                modality=["text"],
                memory_type=["episodic"],
            )
            res_fb = await store.search(q, topk=int(topk), filters=f_fb, expand_graph=True)
            events = _extract_event_hits_v2(res_fb.hits)
        except Exception as exc:
            events = []
            fb_error = f"{type(exc).__name__}: {str(exc)[:160]}"
        fb_latency_ms = (time.perf_counter() - fb_start) * 1000
        executed_calls.append(
            {"api": "event_search_fallback_memory", "count": len(events), "latency_ms": fb_latency_ms, **({"error": fb_error} if fb_error else {})}
        )

    # If effective backend is TKG, remap fact event_ids to TKG event ids (turn-index based).
    if effective_backend == "tkg" and facts:
        from modules.memory.domain.dialog_text_pipeline_v1 import generate_uuid

        def _turn_index_from_source_turn_id(v: object) -> Optional[int]:
            if v is None:
                return None
            if isinstance(v, int):
                return int(v) if v > 0 else None
            s = str(v).strip()
            if not s:
                return None
            if ":" in s:
                try:
                    n = int(s.split(":")[-1])
                    return n if n > 0 else None
                except Exception:
                    return None
            if "_" in s:
                try:
                    n = int(s.split("_")[-1])
                    return n if n > 0 else None
                except Exception:
                    return None
            try:
                n = int(s)
                return n if n > 0 else None
            except Exception:
                return None

        for f in facts:
            sample_id = str(f.get("sample_id") or "").strip()
            if not sample_id:
                continue
            legacy_ids = list(f.get("event_ids") or [])
            src_turn_ids = list(f.get("source_turn_ids") or [])
            tkg_event_ids: List[str] = []
            for stid in src_turn_ids:
                turn_i = _turn_index_from_source_turn_id(stid)
                if turn_i is None:
                    continue
                tkg_event_ids.append(generate_uuid("tkg.dialog.event", f"{tenant_id}|{sample_id}|{turn_i}"))
            if tkg_event_ids:
                f["_legacy_event_ids"] = legacy_ids
                f["event_ids"] = tkg_event_ids
                f["event_id"] = tkg_event_ids[0]

    # 3) Trace References (no extra search)
    refs: List[Dict[str, Any]] = []
    trace_start = time.perf_counter()
    seen_refs: set[str] = set()
    for f in facts:
        for eid in f.get("event_ids", []) or []:
            if eid and eid not in seen_refs:
                refs.append(
                    {
                        "event_ids": [eid],
                        "event_id": eid,
                        "fact_id": f.get("fact_id", ""),
                        "fact_type": f.get("fact_type"),
                        "text": f.get("text", ""),
                        "score": float(f.get("score", 0.0)) * 0.9,
                        "source": "reference_trace",
                    }
                )
                seen_refs.add(eid)
    trace_latency_ms = (time.perf_counter() - trace_start) * 1000
    executed_calls.append({"api": "trace_references", "count": len(refs), "latency_ms": trace_latency_ms})

    # 4) Fusion (fixed weights like benchmark)
    source_boost = {"fact_search": 2.0, "reference_trace": 1.8, "event_search": 1.0}
    all_hits: List[Dict[str, Any]] = []
    for item in facts:
        item["_final_score"] = float(item.get("score") or 0.0) * source_boost["fact_search"]
        all_hits.append(item)
    for item in refs:
        item["_final_score"] = float(item.get("score") or 0.0) * source_boost["reference_trace"]
        all_hits.append(item)
    for item in events:
        item["_final_score"] = float(item.get("score") or 0.0) * source_boost["event_search"]
        all_hits.append(item)

    all_hits.sort(key=lambda x: float(x.get("_final_score", 0.0)), reverse=True)

    deduped: List[Dict[str, Any]] = []
    seen_ids: set[str] = set()
    for hit in all_hits:
        eid = hit.get("event_id")
        fid = hit.get("fact_id")
        key = f"event:{eid}" if eid else f"fact:{fid}"
        if key and key not in seen_ids:
            deduped.append(hit)
            seen_ids.add(key)

    retrieval_latency_ms = (time.perf_counter() - total_start) * 1000
    evidence_items: List[Dict[str, Any]] = list(deduped)

    # 4.2) Optional TKG explain enrichment (does not change benchmark prompt fields by default).
    if backend_norm == "tkg" and effective_backend == "tkg" and tkg_explain and evidence_items:
        explain_fn = getattr(store, "graph_explain_event_evidence", None)
        if callable(explain_fn):
            topn = max(0, min(int(tkg_explain_topn), len(evidence_items)))
            started = time.perf_counter()
            enriched = 0
            for item in evidence_items[:topn]:
                eid = str(item.get("event_id") or "").strip()
                if not eid:
                    continue
                try:
                    ex = await explain_fn(tenant_id=str(tenant_id), event_id=eid)
                except Exception:
                    continue
                item["tkg_explain"] = ex
                enriched += 1
            executed_calls.append(
                {
                    "api": "tkg_explain_event_evidence",
                    "count": int(enriched),
                    "latency_ms": (time.perf_counter() - started) * 1000,
                }
            )

    # 4.5) Optional rerank (benchmark-aligned)
    rerank_latency_ms = 0.0
    rerank_cfg = rerank if isinstance(rerank, dict) else {}
    rerank_enabled = bool(rerank_cfg.get("enabled", False))
    if rerank_enabled and evidence_items:
        from modules.memory.application.rerank_dialog_v1 import (
            EvidenceType,
            RerankConfig,
            RetrievalCandidate,
            build_llm_client_from_fn,
            create_rerank_service,
        )

        original_top_n = int(rerank_cfg.get("top_n", min(int(topk), 20)) or min(int(topk), 20))
        original_top_n = max(1, min(int(topk), original_top_n))
        rerank_pool_size = int(rerank_cfg.get("rerank_pool_size", 30) or 30)
        pool_size = max(int(original_top_n), int(rerank_pool_size))

        candidates_raw = evidence_items[:pool_size]
        candidates: List[RetrievalCandidate] = []
        for e in candidates_raw:
            candidates.append(
                RetrievalCandidate(
                    query_text=q,
                    evidence_text=str(e.get("text") or ""),
                    evidence_type=EvidenceType.from_source(str(e.get("source") or "")),
                    event_id=str(e.get("event_id") or ""),
                    base_score=float(e.get("_final_score") or e.get("score") or 0.0),
                    fact_id=(str(e.get("fact_id")) if e.get("fact_id") else None),
                    timestamp=(str(e.get("timestamp")) if e.get("timestamp") else None),
                    importance=str(e.get("importance") or "medium"),
                    metadata=dict(e),
                )
            )

        llm_client = None
        if str(rerank_cfg.get("model", "noop")) == "llm":
            if rerank_generate is not None:
                llm_client = build_llm_client_from_fn(rerank_generate)
            if llm_client is None and str(llm_policy or "best_effort").lower() == "require":
                raise RuntimeError("Rerank LLM is not configured (llm_policy=require).")

        call_cfg = RerankConfig(
            enabled=True,
            model=str(rerank_cfg.get("model", "noop")),
            top_n=int(pool_size),
            weight_base=float(rerank_cfg.get("weight_base", 0.4)),
            weight_rerank=float(rerank_cfg.get("weight_rerank", 0.5)),
            weight_type=float(rerank_cfg.get("weight_type", 0.1)),
            type_bias=dict(rerank_cfg.get("type_bias") or RerankConfig.default().type_bias),
        )
        service = create_rerank_service(call_cfg, llm_client=llm_client)

        rerank_start = time.perf_counter()
        results = service.rerank(q, candidates)
        rerank_latency_ms = (time.perf_counter() - rerank_start) * 1000

        reranked: List[Dict[str, Any]] = []
        for r in results:
            item = dict(r.candidate.metadata)
            item["_rerank_score"] = float(r.rerank_score)
            item["_final_score"] = float(r.final_score)
            item["_rank"] = int(r.rank)
            reranked.append(item)
        evidence_items = reranked[:original_top_n]
        executed_calls.append(
            {
                "api": "rerank",
                "before": len(candidates),
                "after": len(evidence_items),
                "latency_ms": rerank_latency_ms,
                "model": str(rerank_cfg.get("model", "noop")),
            }
        )

    evidence_ids = [h.get("event_id") for h in evidence_items if h.get("event_id")]
    out: Dict[str, Any] = {
        "strategy": "dialog_v1",
        "query": q,
        "evidence": evidence_ids[: int(topk)],
        "evidence_details": evidence_items[: int(topk)],
    }

    qa_latency_ms = 0.0
    if with_answer:
        answer_text = ""
        try:
            from modules.memory.application.qa_dialog_v1 import QA_SYSTEM_PROMPT_GENERAL, build_qa_user_prompt
            from modules.memory.application.qa_longmemeval import (
                build_longmemeval_prompts,
                extract_question_date_from_time_hints,
                should_use_longmemeval_prompt,
            )
        except Exception as exc:
            raise RuntimeError(f"qa_prompt_import_failed: {exc}") from exc

        if qa_generate is None and str(llm_policy or "best_effort").lower() == "require":
            raise RuntimeError("QA LLM is not configured (llm_policy=require).")

        qa_limit = int(topk)
        task_norm = str(task or "").upper()
        if task_norm == "L2":
            qa_limit = min(qa_limit, int(qa_evidence_cap_l2))
        elif task_norm == "L4":
            qa_limit = min(qa_limit, int(qa_evidence_cap_l4))
        evidence_for_qa = evidence_items[: int(qa_limit)]

        if not evidence_for_qa:
            answer_text = "insufficient information"
        elif qa_generate is None:
            answer_text = "Unable to answer in dummy mode."
        else:
            question_date = extract_question_date_from_time_hints(time_hints)
            system_prompt = QA_SYSTEM_PROMPT_GENERAL
            if should_use_longmemeval_prompt(memory_domain=str(memory_domain), task=str(task or "")) and question_date:
                system_prompt, user_prompt = build_longmemeval_prompts(
                    question=q,
                    question_date=str(question_date),
                    evidence=list(evidence_for_qa),
                    task=str(task or ""),
                )
            else:
                user_prompt = build_qa_user_prompt(query=q, task=str(task or "GENERAL"), evidence=list(evidence_for_qa))
            qa_start = time.perf_counter()
            try:
                answer_text = str(await asyncio.to_thread(qa_generate, system_prompt, user_prompt)).strip()
            except Exception:
                answer_text = "Unable to generate answer due to an error."
            qa_latency_ms = (time.perf_counter() - qa_start) * 1000

        out["answer"] = answer_text

    if debug:
        plan = {
            "api": "search_3way",
            "features": {},
            "thought": "No planner, fixed 3-way search.",
            "latency_ms": retrieval_latency_ms,
            "retrieval_latency_ms": retrieval_latency_ms,
        }
        if rerank_enabled:
            plan["rerank_latency_ms"] = rerank_latency_ms
        if with_answer:
            total_latency_ms = (time.perf_counter() - total_start) * 1000
            plan["qa_latency_ms"] = qa_latency_ms
            plan["total_latency_ms"] = total_latency_ms

        out["debug"] = {
            "plan": plan,
            "executed_calls": executed_calls,
            "evidence_count": len(evidence_items[: int(topk)]),
        }
    return out


async def _retrieval_dialog_v2(
    *,
    store: MemoryPort,
    tenant_id: str,
    user_tokens_norm: List[str],
    user_match_norm: str,
    query: str,
    topk: int,
    memory_domain: str,
    run_id: Optional[str],
    debug: bool,
    with_answer: bool,
    task: str,
    llm_policy: str,
    qa_generate: Optional[Callable[[str, str], str]],
    tkg_explain: bool,
    candidate_k: int,
    seed_topn: int,
    e_vec_oversample: int,
    graph_cap: int,
    rrf_k: int,
    qa_evidence_cap_l2: int,
    qa_evidence_cap_l4: int,
    enable_entity_route: bool,
    enable_time_route: bool,
    entity_hints: Optional[List[str]],
    time_hints: Optional[Dict[str, Any]],
    dialog_v2_weights: Optional[Dict[str, float]],
) -> Dict[str, Any]:
    total_start = time.perf_counter()
    q = str(query or "").strip()
    if not q:
        raise ValueError("query is required")

    K = max(1, int(candidate_k))
    seed_k = max(1, int(seed_topn))
    oversample = max(1, int(e_vec_oversample))

    weights = dict(_DIALOG_V2_DEFAULT_WEIGHTS)
    if isinstance(dialog_v2_weights, dict):
        for k, v in dialog_v2_weights.items():
            try:
                weights[str(k)] = float(v)
            except Exception:
                continue
    # Backward-compatible alias: allow legacy "graph" weight to override event_vec.
    if "event_vec" not in weights and "graph" in weights:
        try:
            weights["event_vec"] = float(weights.get("graph") or 0.0)
        except Exception:
            pass
    if isinstance(dialog_v2_weights, dict) and "graph" in dialog_v2_weights and "event_vec" not in dialog_v2_weights:
        try:
            weights["event_vec"] = float(dialog_v2_weights.get("graph") or weights.get("event_vec") or 0.0)
        except Exception:
            pass
    weights.pop("graph", None)

    executed_calls: List[Dict[str, Any]] = []

    candidates: Dict[str, Dict[str, Any]] = {}
    unmapped_evidence: List[Dict[str, Any]] = []
    # Canonicalization maps to merge the same underlying Event across routes.
    # - logical_event_id: benchmark-compatible id (e.g., conv-26_D1_3)
    # - tkg_event_id: TKG graph node id (UUID-like)
    canonical_by_tkg: Dict[str, str] = {}
    canonical_by_logical: Dict[str, str] = {}
    ROUTE_SCORE_KEY = {
        "E_event_vec": "score_event_vec",
        "E_vec": "score_vec",
        "K_vec": "score_k",
        "EN": "score_en",
        "T": "score_t",
    }
    ROUTE_PRIORITY = {"E_event_vec": 5, "E_vec": 4, "K_vec": 3, "EN": 2, "T": 1}

    def _touch_candidate(
        event_id: str,
        *,
        route: str,
        score: float,
        text: Optional[str] = None,
        timestamp: Optional[str] = None,
        reason: Optional[str] = None,
        extras: Optional[Dict[str, Any]] = None,
        logical_event_id: Optional[str] = None,
        tkg_event_id: Optional[str] = None,
    ) -> None:
        raw_event_id = str(event_id or "").strip()
        logical_id = str(logical_event_id or "").strip() or None
        tkg_id = str(tkg_event_id or "").strip() or None
        if not raw_event_id and not logical_id and not tkg_id:
            return

        # Choose canonical id deterministically to maximize merge opportunities.
        if logical_id and logical_id in canonical_by_logical:
            canonical_id = canonical_by_logical[logical_id]
        elif tkg_id and tkg_id in canonical_by_tkg:
            canonical_id = canonical_by_tkg[tkg_id]
        elif logical_id:
            canonical_id = logical_id
        elif tkg_id:
            canonical_id = tkg_id
        else:
            canonical_id = raw_event_id
        canonical_id = str(canonical_id or "").strip()
        if not canonical_id:
            return

        def _merge_into(dst: Dict[str, Any], src: Dict[str, Any]) -> None:
            try:
                dst["sources"] |= set(src.get("sources") or set())
            except Exception:
                pass
            try:
                dst["reasons"].extend(list(src.get("reasons") or []))
            except Exception:
                pass
            for k in ("score_event_vec", "score_vec", "score_k", "score_en", "score_t"):
                try:
                    dst[k] = max(float(dst.get(k) or 0.0), float(src.get(k) or 0.0))
                except Exception:
                    pass
            if not dst.get("logical_event_id") and src.get("logical_event_id"):
                dst["logical_event_id"] = src.get("logical_event_id")
            if not dst.get("tkg_event_id") and src.get("tkg_event_id"):
                dst["tkg_event_id"] = src.get("tkg_event_id")
            try:
                cur = dst.get("primary_source")
                inc = src.get("primary_source")
                if cur is None or ROUTE_PRIORITY.get(str(inc), 0) > ROUTE_PRIORITY.get(str(cur), 0):
                    dst["primary_source"] = inc
            except Exception:
                pass
            if not dst.get("text") and src.get("text"):
                dst["text"] = src.get("text")
            if not dst.get("timestamp") and src.get("timestamp"):
                dst["timestamp"] = src.get("timestamp")
            try:
                dst["route_meta"].update(dict(src.get("route_meta") or {}))
            except Exception:
                pass

        c = candidates.get(canonical_id)
        if c is None:
            c = {
                "event_id": canonical_id,
                "logical_event_id": None,
                "tkg_event_id": None,
                "sources": set(),
                "reasons": [],
                "score_event_vec": 0.0,
                "score_vec": 0.0,
                "score_k": 0.0,
                "score_en": 0.0,
                "score_t": 0.0,
                "text": None,
                "timestamp": None,
                "primary_source": None,
                "route_meta": {},
            }
            candidates[canonical_id] = c

        # Merge any existing candidates keyed by alternative ids into canonical.
        for alt in (tkg_id, logical_id, raw_event_id):
            if not alt or alt == canonical_id:
                continue
            existing = candidates.get(alt)
            if existing is None:
                continue
            _merge_into(c, existing)
            candidates.pop(alt, None)
        c["sources"].add(route)
        if reason:
            c["reasons"].append(reason)
        key = ROUTE_SCORE_KEY.get(route)
        if key:
            try:
                if float(score or 0.0) > float(c.get(key) or 0.0):
                    c[key] = float(score or 0.0)
            except Exception:
                pass
        # primary source selection by priority
        try:
            cur = c.get("primary_source")
            if cur is None or ROUTE_PRIORITY.get(route, 0) > ROUTE_PRIORITY.get(str(cur), 0):
                c["primary_source"] = route
        except Exception:
            c["primary_source"] = route
        cur_src = c.get("primary_source")
        if timestamp:
            if not c.get("timestamp") or ROUTE_PRIORITY.get(route, 0) >= ROUTE_PRIORITY.get(str(cur_src), 0):
                c["timestamp"] = timestamp
        if text:
            if not c.get("text") or ROUTE_PRIORITY.get(route, 0) >= ROUTE_PRIORITY.get(str(cur_src), 0):
                c["text"] = text
        if extras:
            try:
                c["route_meta"].update(extras)
            except Exception:
                pass

        # Record ids + keep canonicalization maps fresh.
        if logical_id and not c.get("logical_event_id"):
            c["logical_event_id"] = logical_id
        if tkg_id and not c.get("tkg_event_id"):
            c["tkg_event_id"] = tkg_id
        if tkg_id:
            canonical_by_tkg[tkg_id] = canonical_id
        if logical_id:
            canonical_by_logical[logical_id] = canonical_id

    # --- Route_E: Event vector index (replaces graph fulltext search) ---
    e_event_vec_ids: List[str] = []
    e_event_vec_error: Optional[str] = None
    start_event_vec = time.perf_counter()
    try:
        # Backward compat: include legacy event index source so historical vectors remain visible.
        f_ev = SearchFilters(
            tenant_id=str(tenant_id),
            user_id=list(user_tokens_norm),
            user_match=user_match_norm,  # type: ignore[arg-type]
            memory_domain=str(memory_domain),
            modality=["text"],
            memory_type=["semantic"],
            source=[TKG_DIALOG_EVENT_INDEX_SOURCE_V1, "dialog_session_write_v1"],
        )
        res_ev = await store.search(q, topk=int(K), filters=f_ev, expand_graph=False)
        for hit in res_ev.hits:
            md = dict(hit.entry.metadata or {})
            tkg_eid = str(md.get("tkg_event_id") or md.get("node_id") or "").strip() or None
            logical_eid = str(md.get("event_id") or md.get("logical_event_id") or "").strip() or None
            if not tkg_eid and not logical_eid:
                continue
            text = hit.entry.contents[0] if hit.entry.contents else None
            ts = md.get("timestamp_iso") or md.get("t_start") or md.get("t_abs_start") or md.get("created_at")
            _touch_candidate(
                tkg_eid or logical_eid or "",
                route="E_event_vec",
                score=float(hit.score or 0.0),
                text=str(text) if text else None,
                timestamp=str(ts) if ts else None,
                reason="event_index",
                tkg_event_id=tkg_eid,
                logical_event_id=logical_eid,
            )
            e_event_vec_ids.append(str(tkg_eid or logical_eid))
    except Exception as exc:
        e_event_vec_error = f"{type(exc).__name__}: {str(exc)[:160]}"
    executed_calls.append(
        {
            "api": "event_search_event_vec",
            "count": len(list(dict.fromkeys(e_event_vec_ids))),
            "latency_ms": (time.perf_counter() - start_event_vec) * 1000,
            **({"error": e_event_vec_error} if e_event_vec_error else {}),
        }
    )

    # --- Route_E: Utterance vector index ---
    e_vec_error: Optional[str] = None
    e_vec_unique: set[str] = set()
    vec_hits = 0
    start_vec = time.perf_counter()
    try:
        f_vec = SearchFilters(
            tenant_id=str(tenant_id),
            user_id=list(user_tokens_norm),
            user_match=user_match_norm,  # type: ignore[arg-type]
            memory_domain=str(memory_domain),
            run_id=(str(run_id) if run_id else None),
            modality=["text"],
            memory_type=["semantic"],
            source=["tkg_dialog_utterance_index_v1"],
        )
        vec_topk = max(1, K * oversample)
        res_vec = await store.search(q, topk=int(vec_topk), filters=f_vec, expand_graph=False)
        for hit in res_vec.hits:
            vec_hits += 1
            md = dict(hit.entry.metadata or {})
            tkg_eid = str(md.get("tkg_event_id") or "").strip() or None
            logical_eid = str(md.get("event_id") or "").strip() or None
            extra_ids = md.get("tkg_event_ids")
            tkg_ids: List[str] = []
            if tkg_eid:
                tkg_ids.append(tkg_eid)
            if isinstance(extra_ids, (list, tuple)):
                for item in extra_ids:
                    val = str(item or "").strip()
                    if val:
                        tkg_ids.append(val)
            if tkg_ids:
                tkg_ids = list(dict.fromkeys(tkg_ids))
            text = hit.entry.contents[0] if hit.entry.contents else None
            ts = md.get("timestamp") or md.get("timestamp_iso") or md.get("created_at")
            if not tkg_ids and not logical_eid:
                unmapped_evidence.append(
                    {
                        "event_id": None,
                        "tkg_event_id": None,
                        "score": float(hit.score or 0.0),
                        "source": "utterance_search_unmapped",
                        "text": str(text) if text else "",
                        "timestamp": str(ts) if ts else None,
                        "unmapped_to_event": True,
                        "evidence_id": md.get("tkg_utterance_id") or getattr(hit, "id", None),
                        "utterance_id": md.get("tkg_utterance_id"),
                    }
                )
                continue
            if tkg_ids:
                for tid in tkg_ids:
                    e_vec_unique.add(tid)
                    _touch_candidate(
                        tid if (len(tkg_ids) > 1 or not logical_eid) else (logical_eid or tid),
                        route="E_vec",
                        score=float(hit.score or 0.0),
                        text=str(text) if text else None,
                        timestamp=str(ts) if ts else None,
                        reason="utterance_index",
                        extras={"utterance_id": getattr(hit, "id", None)},
                        logical_event_id=(logical_eid if len(tkg_ids) == 1 else None),
                        tkg_event_id=tid,
                    )
            else:
                _touch_candidate(
                    logical_eid or "",
                    route="E_vec",
                    score=float(hit.score or 0.0),
                    text=str(text) if text else None,
                    timestamp=str(ts) if ts else None,
                    reason="utterance_index",
                    extras={"utterance_id": getattr(hit, "id", None)},
                    logical_event_id=logical_eid,
                    tkg_event_id=None,
                )
    except Exception as exc:
        e_vec_error = f"{type(exc).__name__}: {str(exc)[:160]}"
    executed_calls.append(
        {
            "api": "event_search_utterance_vec",
            "hits": vec_hits,
            "unique_events": len(e_vec_unique),
            "latency_ms": (time.perf_counter() - start_vec) * 1000,
            **({"error": e_vec_error} if e_vec_error else {}),
        }
    )

    # --- Route_K: Knowledge/fact vector index (best-effort) ---
    k_error: Optional[str] = None
    k_hits = 0
    start_k = time.perf_counter()
    try:
        f_k = SearchFilters(
            tenant_id=str(tenant_id),
            user_id=list(user_tokens_norm),
            user_match=user_match_norm,  # type: ignore[arg-type]
            memory_domain=str(memory_domain),
            run_id=(str(run_id) if run_id else None),
            modality=["text"],
            memory_type=["semantic"],
            source=["locomo_text_pipeline"],
        )
        res_k = await store.search(q, topk=int(K), filters=f_k, expand_graph=False)
        facts = _extract_fact_hits_v2(res_k.hits)
        for fact in facts:
            k_hits += 1
            for eid in fact.get("event_ids") or []:
                ev_id = str(eid or "").strip()
                if not ev_id:
                    continue
                _touch_candidate(
                    ev_id,
                    route="K_vec",
                    score=float(fact.get("score") or 0.0),
                    text=str(fact.get("text") or "") if fact.get("text") else None,
                    reason="fact_search",
                    extras={"fact_id": fact.get("fact_id")},
                    logical_event_id=ev_id,
                )
    except Exception as exc:
        k_error = f"{type(exc).__name__}: {str(exc)[:160]}"
    executed_calls.append(
        {
            "api": "fact_search",
            "count": int(k_hits),
            "latency_ms": (time.perf_counter() - start_k) * 1000,
            **({"error": k_error} if k_error else {}),
        }
    )

    # --- Route_EN: Entity view (best-effort) ---
    en_error: Optional[str] = None
    en_labels: List[str] = []
    en_events: int = 0
    start_en = time.perf_counter()
    if enable_entity_route:
        import re

        labels: List[str] = []
        if entity_hints:
            labels.extend([str(x).strip() for x in entity_hints if str(x).strip()])
        labels.extend([m for m in re.findall(r"\\bface\\d+\\b", q, flags=re.I)])
        labels.extend([m for m in re.findall(r"\\b[A-Z][a-z]{2,}(?:\\s+[A-Z][a-z]{2,})*\\b", q)])
        # normalize + dedup
        en_labels = list(dict.fromkeys([x for x in labels if x]))

        if en_labels:
            resolve_fn = getattr(store, "graph_resolve_entities", None)
            entity_ids: List[str] = []
            entity_scores: Dict[str, float] = {}
            if callable(resolve_fn):
                for name in en_labels:
                    try:
                        hits = await resolve_fn(tenant_id=tenant_id, name=name, entity_type="PERSON", limit=5)
                        for h in hits or []:
                            ent_id = str(h.get("entity_id") or "").strip()
                            if not ent_id:
                                continue
                            entity_ids.append(ent_id)
                            try:
                                entity_scores[ent_id] = max(float(entity_scores.get(ent_id, 0.0)), float(h.get("score") or 0.0))
                            except Exception:
                                entity_scores.setdefault(ent_id, 0.0)
                    except Exception:
                        continue
            if not entity_ids:
                try:
                    from modules.memory.domain.dialog_text_pipeline_v1 import generate_uuid

                    def _stable_entity_id(label: str) -> str:
                        key = f"tenant={tenant_id}|domain={memory_domain}|users={'|'.join([str(x) for x in user_tokens_norm])}|speaker={label}"
                        return generate_uuid("tkg.dialog.entity", key)

                    for name in en_labels:
                        entity_ids.append(_stable_entity_id(name))
                        entity_scores.setdefault(entity_ids[-1], 1.0)
                except Exception:
                    entity_ids = []

            if entity_ids:
                entity_ids = list(dict.fromkeys(entity_ids))
                list_events_fn = getattr(store, "graph_list_events", None)
                if callable(list_events_fn):
                    for ent_id in entity_ids:
                        try:
                            evs = await list_events_fn(tenant_id=tenant_id, entity_id=ent_id, limit=K)
                            for ev in evs or []:
                                eid = str(ev.get("id") or ev.get("event_id") or "").strip()
                                if not eid:
                                    continue
                                en_events += 1
                                score = float(entity_scores.get(ent_id, 0.8) or 0.8)
                                _touch_candidate(
                                    eid,
                                    route="EN",
                                    score=score,
                                    reason=f"entity:{ent_id}",
                                    tkg_event_id=eid,
                                )
                        except Exception:
                            continue
                else:
                    en_error = "graph_list_events_unavailable"
    else:
        en_error = "entity_route_disabled"

    executed_calls.append(
        {
            "api": "entity_route",
            "labels": en_labels,
            "events": int(en_events),
            "latency_ms": (time.perf_counter() - start_en) * 1000,
            **({"error": en_error} if en_error else {}),
        }
    )

    # --- Route_T: TimeSlice view (best-effort, absolute time only) ---
    t_error: Optional[str] = None
    t_events: int = 0
    t_reason: Optional[str] = None
    start_iso: Optional[str] = None
    end_iso: Optional[str] = None
    start_t = time.perf_counter()
    if enable_time_route:
        start_iso, end_iso, t_reason = _parse_time_window(q, time_hints=time_hints)
        if start_iso or end_iso:
            list_ts_fn = getattr(store, "graph_list_timeslices_range", None)
            if callable(list_ts_fn):
                try:
                    ts_items = await list_ts_fn(
                        tenant_id=tenant_id,
                        start_iso=start_iso,
                        end_iso=end_iso,
                        kind="dialog_session",
                        limit=K,
                    )
                    for ts in ts_items or []:
                        for eid in ts.get("event_ids") or []:
                            ev_id = str(eid or "").strip()
                            if not ev_id:
                                continue
                            t_events += 1
                            _touch_candidate(
                                ev_id,
                                route="T",
                                score=0.7,
                                reason=f"timeslice:{ts.get('id')}",
                                tkg_event_id=ev_id,
                            )
                except Exception as exc:
                    t_error = f"{type(exc).__name__}: {str(exc)[:160]}"
            else:
                t_error = "timeslice_range_unavailable"
        else:
            t_error = "no_time_hint"
    else:
        t_error = "time_route_disabled"

    executed_calls.append(
        {
            "api": "time_route",
            "time_window": {"start": (start_iso if enable_time_route else None), "end": (end_iso if enable_time_route else None)},
            "events": int(t_events),
            "latency_ms": (time.perf_counter() - start_t) * 1000,
            "reason": t_reason,
            **({"error": t_error} if t_error else {}),
        }
    )

    # --- Candidate scoring (RRF + recency) ---
    def _ranked(score_key: str) -> List[str]:
        items = [eid for eid, c in candidates.items() if float(c.get(score_key) or 0.0) > 0.0]
        items.sort(key=lambda eid: float(candidates[eid].get(score_key) or 0.0), reverse=True)
        return items

    route_lists = {
        "event_vec": _ranked("score_event_vec"),
        "vec": _ranked("score_vec"),
        "knowledge": _ranked("score_k"),
        "entity": _ranked("score_en"),
        "time": _ranked("score_t"),
    }

    for c in candidates.values():
        c["_rrf_score"] = 0.0

    for route, items in route_lists.items():
        weight = float(weights.get(route, 1.0))
        for rank, eid in enumerate(items, start=1):
            candidates[eid]["_rrf_score"] = float(candidates[eid].get("_rrf_score") or 0.0) + weight * (1.0 / (float(rrf_k) + rank))

    for c in candidates.values():
        rec = _recency_score_from_iso(c.get("timestamp"))
        c["_recency_score"] = rec
        c["_base_score"] = float(c.get("_rrf_score") or 0.0) + float(weights.get("recency", 0.0)) * float(rec)

    # --- Candidate selection (E_event_vec cap + dynamic fill) ---
    e_event_vec_unique = []
    if e_event_vec_ids:
        seen_event_vec = set()
        # order by score_event_vec desc
        event_sorted = sorted(
            [canonical_by_tkg.get(eid, eid) for eid in e_event_vec_ids if canonical_by_tkg.get(eid, eid) in candidates],
            key=lambda eid: float(candidates[str(eid)].get("score_event_vec") or 0.0),
            reverse=True,
        )
        for eid in event_sorted:
            if eid in seen_event_vec:
                continue
            seen_event_vec.add(eid)
            e_event_vec_unique.append(str(eid))

    selected: List[str] = []
    selected_set: set[str] = set()
    graph_cap = max(0, min(int(graph_cap), K))
    if e_event_vec_unique and graph_cap > 0:
        for eid in e_event_vec_unique[:graph_cap]:
            if eid in selected_set:
                continue
            selected.append(eid)
            selected_set.add(eid)

    if len(selected) < K:
        remaining = [eid for eid in candidates.keys() if eid not in selected_set]
        remaining.sort(key=lambda eid: float(candidates[eid].get("_base_score") or 0.0), reverse=True)
        selected.extend(remaining[: max(0, K - len(selected))])

    # If graph route unavailable, fall back to top base scores directly.
    if not selected and candidates:
        selected = sorted(candidates.keys(), key=lambda eid: float(candidates[eid].get("_base_score") or 0.0), reverse=True)[:K]

    # --- Explain expansion (single-hop evidence) ---
    explain_fn = getattr(store, "graph_explain_event_evidence", None)
    explain_count = 0
    if tkg_explain and callable(explain_fn) and selected:
        seeds = sorted(selected, key=lambda eid: float(candidates[eid].get("_base_score") or 0.0), reverse=True)[:seed_k]
        started = time.perf_counter()
        for eid in seeds:
            explain_event_id = str((candidates.get(eid) or {}).get("tkg_event_id") or "").strip()
            if not explain_event_id:
                continue
            try:
                ex = await explain_fn(tenant_id=str(tenant_id), event_id=explain_event_id)
            except Exception:
                continue
            candidates[eid]["tkg_explain"] = ex
            explain_count += 1
            # light-weight graph signal
            try:
                sig = 0.0
                sig += 0.3 * min(len(ex.get("utterances") or []), 3)
                sig += 0.4 * min(len(ex.get("knowledge") or []), 3)
                sig += 0.2 * min(len(ex.get("entities") or []), 3)
                sig += 0.1 * min(len(ex.get("timeslices") or []), 2)
                candidates[eid]["_graph_signal"] = sig
            except Exception:
                candidates[eid]["_graph_signal"] = 0.0
        executed_calls.append(
            {
                "api": "tkg_explain_event_evidence",
                "count": int(explain_count),
                "latency_ms": (time.perf_counter() - started) * 1000,
            }
        )

    # --- Final scoring ---
    for eid in selected:
        c = candidates[eid]
        base = float(c.get("_base_score") or 0.0)
        sig = float(c.get("_graph_signal") or 0.0)
        try:
            multi_routes = len(set(c.get("sources") or []))
        except Exception:
            multi_routes = 0
        multi_bonus = max(0, min(int(multi_routes) - 1, 4))
        c["_multi_bonus"] = float(multi_bonus)
        c["_final_score"] = (
            base
            + float(weights.get("signal", 0.0)) * sig
            + float(weights.get("multi", 0.03)) * float(multi_bonus)
        )

    # sort selected by final score
    selected.sort(key=lambda eid: float(candidates[eid].get("_final_score") or 0.0), reverse=True)

    evidence_items: List[Dict[str, Any]] = []
    for eid in selected[: int(topk)]:
        c = candidates[eid]
        out_event_id = str(c.get("logical_event_id") or eid)
        item = {
            "event_id": out_event_id,
            "tkg_event_id": c.get("tkg_event_id"),
            "score": float(c.get("_final_score") or 0.0),
            "source": c.get("primary_source") or "event_search",
            "text": c.get("text") or "",
            "timestamp": c.get("timestamp"),
            "_base_score": c.get("_base_score"),
            "_recency_score": c.get("_recency_score"),
            "_multi_bonus": c.get("_multi_bonus"),
            "sources": sorted(list(c.get("sources") or [])),
            "route_scores": {
                "event_vec": c.get("score_event_vec", 0.0),
                "vec": c.get("score_vec", 0.0),
                "knowledge": c.get("score_k", 0.0),
                "entity": c.get("score_en", 0.0),
                "time": c.get("score_t", 0.0),
            },
        }
        if "tkg_explain" in c:
            item["tkg_explain"] = c.get("tkg_explain")
        evidence_items.append(item)

    if unmapped_evidence and len(evidence_items) < int(topk):
        unmapped_sorted = sorted(unmapped_evidence, key=lambda x: float(x.get("score") or 0.0), reverse=True)
        remaining = max(0, int(topk) - len(evidence_items))
        evidence_items.extend(unmapped_sorted[:remaining])

    evidence_ids = [h.get("event_id") for h in evidence_items if h.get("event_id")]
    out: Dict[str, Any] = {
        "strategy": "dialog_v2",
        "query": q,
        "evidence": evidence_ids[: int(topk)],
        "evidence_details": evidence_items[: int(topk)],
    }

    qa_latency_ms = 0.0
    if with_answer:
        answer_text = ""
        try:
            from modules.memory.application.qa_dialog_v1 import QA_SYSTEM_PROMPT_GENERAL, build_qa_user_prompt
            from modules.memory.application.qa_longmemeval import (
                build_longmemeval_prompts,
                extract_question_date_from_time_hints,
                should_use_longmemeval_prompt,
            )
        except Exception as exc:
            raise RuntimeError(f"qa_prompt_import_failed: {exc}") from exc

        if qa_generate is None:
            try:
                from modules.memory.application.llm_adapter import build_llm_from_config, build_llm_from_env

                adapter = build_llm_from_config('qa')
                if adapter is None:
                    adapter = build_llm_from_env()
            except Exception:
                adapter = None

            if adapter is not None:
                def _gen(system_prompt: str, user_prompt: str) -> str:
                    return adapter.generate(
                        [
                            {"role": "system", "content": system_prompt},
                            {"role": "user", "content": user_prompt},
                        ]
                    )

                qa_generate = _gen

        if qa_generate is None and str(llm_policy or "best_effort").lower() == "require":
            raise RuntimeError("QA LLM is not configured (llm_policy=require).")

        evidence_for_qa = evidence_items[: int(topk)]
        if not evidence_for_qa:
            answer_text = "insufficient information"
        elif qa_generate is None:
            answer_text = "Unable to answer in dummy mode."
        else:
            question_date = extract_question_date_from_time_hints(time_hints)
            system_prompt = QA_SYSTEM_PROMPT_GENERAL
            if should_use_longmemeval_prompt(memory_domain=str(memory_domain), task=str(task or "")) and question_date:
                system_prompt, user_prompt = build_longmemeval_prompts(
                    question=q,
                    question_date=str(question_date),
                    evidence=list(evidence_for_qa),
                    task=str(task or ""),
                )
            else:
                user_prompt = build_qa_user_prompt(query=q, task=str(task or "GENERAL"), evidence=list(evidence_for_qa))
            qa_start = time.perf_counter()
            try:
                answer_text = str(await asyncio.to_thread(qa_generate, system_prompt, user_prompt)).strip()
            except Exception:
                answer_text = "Unable to generate answer due to an error."
            qa_latency_ms = (time.perf_counter() - qa_start) * 1000
        out["answer"] = answer_text

    if debug:
        retrieval_latency_ms = (time.perf_counter() - total_start) * 1000
        plan = {
            "api": "dialog_v2_parallel",
            "candidate_k": K,
            "seed_topn": seed_k,
            "graph_cap": max(0, min(int(graph_cap), K)),
            "rrf_k": int(rrf_k),
            "latency_ms": retrieval_latency_ms,
            "retrieval_latency_ms": retrieval_latency_ms,
        }
        if with_answer:
            total_latency_ms = (time.perf_counter() - total_start) * 1000
            plan["qa_latency_ms"] = qa_latency_ms
            plan["total_latency_ms"] = total_latency_ms
        out["debug"] = {
            "plan": plan,
            "executed_calls": executed_calls,
            "evidence_count": len(evidence_items[: int(topk)]),
        }

    return out
