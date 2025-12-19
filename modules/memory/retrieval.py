from __future__ import annotations

from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple
import asyncio
import time

from modules.memory.contracts.memory_models import SearchFilters
from modules.memory.ports.memory_port import MemoryPort


def _normalize_user_tokens(user_tokens: Sequence[str]) -> List[str]:
    out = [str(x).strip() for x in (user_tokens or []) if str(x).strip()]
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


async def retrieval(
    store: MemoryPort,
    *,
    tenant_id: str,
    user_tokens: Sequence[str],
    query: str,
    strategy: str = "dialog_v1",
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
) -> Dict[str, Any]:
    """High-level retrieval orchestration.

    `dialog_v1` aligns with benchmark's fixed 3-way search + fusion:
    - fact_search (semantic) -> trace_references -> event_search (episodic) -> weighted fusion + dedup
    """
    total_start = time.perf_counter()
    if str(strategy or "").lower() != "dialog_v1":
        raise ValueError(f"unsupported strategy: {strategy}")
    backend_norm = str(backend or "memory").strip().lower()
    if backend_norm not in ("memory", "tkg"):
        raise ValueError(f"unsupported backend: {backend}")
    q = str(query or "").strip()
    if not q:
        raise ValueError("query is required")

    user_tokens_norm = _normalize_user_tokens(user_tokens)
    user_match_norm = "all" if str(user_match or "all").lower() != "any" else "any"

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

        evidence_for_qa = evidence_items[: int(topk)]
        # Contract: when there is no evidence, we should return a stable
        # "insufficient information" answer even if a QA LLM is configured.
        # This keeps behavior predictable across environments (with/without LLM).
        if not evidence_for_qa:
            answer_text = "insufficient information"
        elif qa_generate is None:
            answer_text = "Unable to answer in dummy mode."
        else:
            user_prompt = build_qa_user_prompt(query=q, task=str(task or "GENERAL"), evidence=list(evidence_for_qa))
            qa_start = time.perf_counter()
            try:
                answer_text = str(await asyncio.to_thread(qa_generate, QA_SYSTEM_PROMPT_GENERAL, user_prompt)).strip()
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
