from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from modules.memory.contracts.memory_models import MemoryEntry, SearchFilters
from modules.memory.ports.memory_port import MemoryPort
from modules.memory.domain.dialog_text_pipeline_v1 import (
    generate_uuid,
    fact_item_to_entry,
)


FactExtractor = Callable[[List[Dict[str, Any]]], List[Dict[str, Any]]]


@dataclass(frozen=True)
class SessionWriteResult:
    status: str  # ok | skipped_existing | failed
    session_id: str
    version: str | None
    marker_id: str
    written_entries: int
    written_links: int
    deleted_fact_ids: int
    trace: Dict[str, Any]


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _normalize_user_tokens(user_tokens: Sequence[str]) -> List[str]:
    out = [str(x).strip() for x in (user_tokens or []) if str(x).strip()]
    if not out:
        raise ValueError("user_tokens must be non-empty")
    # stable order for marker id
    return list(sorted(dict.fromkeys(out)))


def _normalize_turns(turns: Sequence[Dict[str, Any]]) -> List[Dict[str, Any]]:
    out: List[Dict[str, Any]] = []
    for t in turns or []:
        if not isinstance(t, dict):
            continue
        text = str(t.get("text") or t.get("content") or "").strip()
        if not text:
            continue
        blip_caption = t.get("blip_caption")
        if blip_caption:
            cap = str(blip_caption).strip()
            if cap and "[Image:" not in text:
                # Keep compatibility with benchmark step1_convert_events.py formatting.
                text = f"{text} [Image: {cap}]"
        dia_id = t.get("dia_id")
        speaker = t.get("speaker")
        role = t.get("role")
        if not speaker and role:
            speaker = str(role)
        session_idx = t.get("session_idx", t.get("session"))
        try:
            session_idx_norm = int(session_idx) if session_idx is not None else None
        except Exception:
            session_idx_norm = None
        session_date_time = t.get("session_date_time") or t.get("session_datetime") or t.get("session_ref_time")
        out.append(
            {
                "dia_id": (str(dia_id).strip() if dia_id else None),
                "speaker": (str(speaker).strip() if speaker else "Unknown"),
                "text": text,
                "timestamp_iso": t.get("timestamp_iso"),
                "session_idx": session_idx_norm,
                "session_date_time": (str(session_date_time).strip() if session_date_time else None),
                "blip_caption": (str(blip_caption).strip() if blip_caption else None),
            }
        )
    if not out:
        raise ValueError("turns is empty after normalization")
    return out


def _marker_search_filters(
    *,
    tenant_id: str,
    user_tokens: List[str],
    user_match: str,
    memory_domain: str,
    session_id: str,
) -> SearchFilters:
    return SearchFilters(
        tenant_id=str(tenant_id),
        user_id=list(user_tokens),
        user_match=("all" if str(user_match or "all").lower() != "any" else "any"),
        memory_domain=str(memory_domain),
        run_id=str(session_id),
        memory_type=["semantic"],
        modality=["text"],
        source=["dialog_session_marker"],
    )


def _make_marker_id(*, tenant_id: str, memory_domain: str, session_id: str, user_tokens: List[str]) -> str:
    # Make collisions across tenants/users impossible.
    key = f"tenant={tenant_id}|domain={memory_domain}|session={session_id}|users={'|'.join(user_tokens)}"
    return generate_uuid("memory.session_marker", key)


def _make_marker_entry(
    *,
    marker_id: str,
    tenant_id: str,
    user_tokens: List[str],
    memory_domain: str,
    session_id: str,
    status: str,
    overwrite_existing: bool,
    event_ids: List[str],
    timeslice_ids: List[str],
    fact_ids: List[str],
    written_links: int,
    version: Optional[str],
    error_reason: Optional[str],
    started_at: str,
    completed_at: Optional[str],
) -> MemoryEntry:
    md: Dict[str, Any] = {
        "tenant_id": tenant_id,
        "user_id": list(user_tokens),
        "memory_domain": memory_domain,
        "run_id": session_id,
        "source": "dialog_session_marker",
        "node_type": "session_marker",
        "status": status,
        "overwrite_existing": bool(overwrite_existing),
        "event_ids": list(event_ids),
        "timeslice_ids": list(timeslice_ids),
        "fact_ids": list(fact_ids),
        "written_links": int(written_links),
        "version": version,
        "started_at": started_at,
        "completed_at": completed_at,
    }
    if error_reason:
        md["error_reason"] = str(error_reason)[:500]
    return MemoryEntry(
        id=marker_id,
        kind="semantic",
        modality="text",
        contents=[f"session_marker {session_id}"],
        metadata=md,
    )


async def session_write(
    store: MemoryPort,
    *,
    tenant_id: str,
    user_tokens: Sequence[str],
    session_id: str,
    turns: Sequence[Dict[str, Any]],
    memory_domain: str = "dialog",
    user_match: str = "all",
    overwrite_existing: bool = False,
    extract: bool = True,
    write_events: bool = True,
    write_facts: bool = True,
    graph_upsert: bool = True,
    graph_policy: str = "best_effort",  # require | best_effort
    llm_policy: str = "require",  # require | best_effort
    fact_extractor: Optional[FactExtractor] = None,
    reference_time_iso: Optional[str] = None,
    turn_interval_seconds: int = 60,
) -> Dict[str, Any]:
    """Dialogue session ingestion (TKG-first): turns -> Knowledge (LLM) -> TKG graph + vector indexes.

    Key properties:
    - session_id idempotency via session_marker
    - overwrite_existing deletes stale fact/knowledge index entries (vector-side)
    - TKG is the primary graph: write via graph_upsert_v0
    - vector writes are limited to:
      - fact/knowledge index entries (semantic, benchmark-compatible for fact_search)
      - utterance index entries (semantic, source=tkg_dialog_utterance_index_v1)
    """
    if not str(session_id or "").strip():
        raise ValueError("session_id is required")
    user_tokens_norm = _normalize_user_tokens(user_tokens)
    turns_norm = _normalize_turns(turns)

    marker_id = _make_marker_id(
        tenant_id=str(tenant_id),
        memory_domain=str(memory_domain),
        session_id=str(session_id),
        user_tokens=user_tokens_norm,
    )

    trace: Dict[str, Any] = {
        "tenant_id": str(tenant_id),
        "memory_domain": str(memory_domain),
        "session_id": str(session_id),
        "overwrite_existing": bool(overwrite_existing),
        "extract": bool(extract),
        "write_events": bool(write_events),
        "write_facts": bool(write_facts),
        "graph_upsert": bool(graph_upsert),
        "graph_policy": str(graph_policy),
    }

    # 1) Idempotency check via marker
    marker_filters = _marker_search_filters(
        tenant_id=str(tenant_id),
        user_tokens=user_tokens_norm,
        user_match=user_match,
        memory_domain=str(memory_domain),
        session_id=str(session_id),
    )
    marker_md: Dict[str, Any] = {}
    marker_status = ""
    # Prefer a strict by-id get (if available) over ANN search: markers must never match across sessions.
    marker_get_fn = getattr(store, "get", None)
    if callable(marker_get_fn):
        try:
            marker_entry = await marker_get_fn(str(marker_id))
            trace["marker_lookup"] = "get"
            if marker_entry is not None:
                marker_md = dict(marker_entry.metadata or {})
                marker_status = str(marker_md.get("status") or "")
            else:
                trace["marker_lookup"] = "get_miss"
        except Exception as e:
            trace["marker_get_error"] = str(e)[:200]
            trace["marker_lookup"] = "get_error"
    else:
        try:
            marker_res = await store.search(
                f"session_marker {session_id}",
                topk=1,
                filters=marker_filters,
                expand_graph=False,
            )
        except Exception as e:
            marker_res = None
            trace["marker_search_error"] = str(e)[:200]

        marker_hit = (marker_res.hits[0] if (marker_res and marker_res.hits) else None)
        marker_md = dict(marker_hit.entry.metadata) if marker_hit else {}
        marker_status = str(marker_md.get("status") or "")
        trace["marker_lookup"] = "search"

    if marker_status == "completed" and not overwrite_existing:
        return SessionWriteResult(
            status="skipped_existing",
            session_id=str(session_id),
            version=str(marker_md.get("version") or "") or None,
            marker_id=marker_id,
            written_entries=0,
            written_links=0,
            deleted_fact_ids=0,
            trace={**trace, "skipped_reason": "marker_completed"},
        ).__dict__

    # 2) Overwrite: remember previous fact_ids; we will delete only the stale ones after a successful write.
    deleted_fact_ids = 0
    old_fact_ids: List[str] = []
    if marker_status == "completed" and overwrite_existing:
        old_fact_ids = [str(x) for x in (marker_md.get("fact_ids") or []) if str(x).strip()]
        trace["overwrite_old_fact_ids"] = len(old_fact_ids)

    # 3) Marker lifecycle: in_progress -> (write) -> completed/failed
    started_at = _now_iso()
    marker_in_progress = _make_marker_entry(
        marker_id=marker_id,
        tenant_id=str(tenant_id),
        user_tokens=user_tokens_norm,
        memory_domain=str(memory_domain),
        session_id=str(session_id),
        status="in_progress",
        overwrite_existing=overwrite_existing,
        event_ids=[],
        timeslice_ids=[],
        fact_ids=[],
        written_links=0,
        version=None,
        error_reason=None,
        started_at=started_at,
        completed_at=None,
    )

    try:
        await store.write([marker_in_progress], links=None, upsert=True)
    except Exception as e:
        # Marker is best-effort; do not block the main write.
        trace["marker_write_in_progress_error"] = str(e)[:200]

    try:
        # 4) Build Knowledge/Facts (LLM extraction; required by default via llm_policy="require")
        facts_raw: List[Dict[str, Any]] = []
        facts_skipped_reason: Optional[str] = None
        if extract and write_facts:
            if fact_extractor is None:
                # Default extractor (BYOK/platform-managed) aligned with benchmark v2 TKG knowledge prompt/schema.
                try:
                    from modules.memory.application.knowledge_extractor_dialog_tkg_v1 import (
                        build_dialog_tkg_knowledge_extractor_v1_from_env,
                    )

                    fact_extractor = build_dialog_tkg_knowledge_extractor_v1_from_env(
                        session_id=str(session_id),
                        reference_time_iso=reference_time_iso,
                    )
                    if fact_extractor is not None:
                        trace["fact_extractor"] = "dialog_tkg_knowledge_from_env"
                except Exception:
                    fact_extractor = None

            if fact_extractor is None:
                if str(llm_policy or "best_effort").lower() == "require":
                    raise RuntimeError("LLM TKG knowledge extractor is not configured (llm_policy=require).")
                facts_skipped_reason = "llm_missing"
                facts_raw = []
            else:
                out = fact_extractor(list(turns_norm))
                if isinstance(out, dict) and isinstance(out.get("facts"), list):
                    facts_raw = list(out.get("facts") or [])
                elif isinstance(out, list):
                    facts_raw = list(out)
                else:
                    facts_raw = []
        else:
            facts_raw = []
            if not extract:
                facts_skipped_reason = "extract_disabled"
            elif not write_facts:
                facts_skipped_reason = "write_facts_disabled"
        if facts_skipped_reason:
            trace["facts_skipped_reason"] = facts_skipped_reason

        # 4.5) Prepare TKG graph build + utterance vector index entries (pure; no I/O).
        # Note: we upsert the graph BEFORE vector writes to avoid leaving a "vector-only" partial state
        # when graph_policy="require" and the graph write fails.
        tkg_build = None
        tkg_index_entries: List[MemoryEntry] = []
        tkg_index_ids: List[str] = []
        if graph_upsert and write_events:
            try:
                from modules.memory.domain.dialog_tkg_graph_v1 import build_dialog_graph_upsert_v1
                from modules.memory.domain.dialog_tkg_vector_index_v1 import build_dialog_tkg_utterance_index_entries_v1

                tkg_build = build_dialog_graph_upsert_v1(
                    tenant_id=str(tenant_id),
                    session_id=str(session_id),
                    user_tokens=list(user_tokens_norm),
                    turns=list(turns_norm),
                    memory_domain=str(memory_domain),
                    facts_raw=list(facts_raw),
                    reference_time_iso=reference_time_iso,
                    turn_interval_seconds=int(turn_interval_seconds),
                )
                tkg_index = build_dialog_tkg_utterance_index_entries_v1(
                    tenant_id=str(tenant_id),
                    session_id=str(session_id),
                    user_tokens=list(user_tokens_norm),
                    memory_domain=str(memory_domain),
                    turns=list(turns_norm),
                    graph_build=tkg_build,
                )
                tkg_index_entries = list(tkg_index.entries)
                tkg_index_ids = list(tkg_index.index_ids)
                trace["tkg_vector_index_entries"] = len(tkg_index_entries)
            except Exception as e:
                trace["tkg_vector_index_error"] = f"{type(e).__name__}: {str(e)[:240]}"
                if str(graph_policy or "best_effort").lower() == "require":
                    raise

        # 4.6) Upsert TKG graph first (graph is the primary truth source).
        graph_status = "skipped"
        graph_error: Optional[str] = None
        if graph_upsert:
            try:
                graph_fn = getattr(store, "graph_upsert_v0", None)
                if callable(graph_fn):
                    if tkg_build is None:
                        from modules.memory.domain.dialog_tkg_graph_v1 import build_dialog_graph_upsert_v1

                        tkg_build = build_dialog_graph_upsert_v1(
                            tenant_id=str(tenant_id),
                            session_id=str(session_id),
                            user_tokens=list(user_tokens_norm),
                            turns=list(turns_norm),
                            memory_domain=str(memory_domain),
                            facts_raw=list(facts_raw),
                            reference_time_iso=reference_time_iso,
                            turn_interval_seconds=int(turn_interval_seconds),
                        )
                    await graph_fn(tkg_build.request)
                    graph_status = "ok"
                    trace["graph_ids"] = tkg_build.graph_ids
                    if tkg_index_ids:
                        trace["tkg_vector_index_ids"] = list(tkg_index_ids)
                else:
                    graph_status = "unsupported"
                    if str(graph_policy or "best_effort").lower() == "require":
                        raise RuntimeError("graph_upsert_v0 not supported by this store")
            except Exception as ge:
                if isinstance(ge, NotImplementedError):
                    graph_status = "unsupported"
                else:
                    graph_status = "failed"
                graph_error = f"{type(ge).__name__}: {str(ge)[:240]}"
                if str(graph_policy or "best_effort").lower() == "require":
                    trace["graph_upsert_status"] = graph_status
                    trace["graph_upsert_error"] = graph_error
                    raise

        trace["graph_upsert_status"] = graph_status
        if graph_error:
            trace["graph_upsert_error"] = graph_error

        # 5) Build vector entries to write:
        # - fact/knowledge index entries (semantic, benchmark-compatible)
        # - utterance index entries (semantic, internal source)
        entries_to_write: List[MemoryEntry] = []

        fact_ids_built: List[str] = []
        if write_facts and facts_raw:
            for i, fact in enumerate(list(facts_raw)):
                fact_for_entry = dict(fact)
                # `fact_item_to_entry` uses sample_id/source_sample_id to build deterministic UUIDs.
                # In our `session_write` contract, the stable sample_id is the session_id (not LLM-provided).
                fact_for_entry["source_sample_id"] = str(session_id)
                fact_for_entry["sample_id"] = str(session_id)
                ent, fid = fact_item_to_entry(
                    fact_for_entry,
                    fact_idx=i,
                    tenant_id=str(tenant_id),
                    user_prefix="locomo_user_",
                    source="locomo_text_pipeline",
                )
                if ent is None or fid is None:
                    continue
                md = dict(ent.metadata or {})
                md["tenant_id"] = str(tenant_id)
                md["user_id"] = list(user_tokens_norm)
                md["memory_domain"] = str(memory_domain)
                md["run_id"] = str(session_id)
                md["node_type"] = "fact"
                md["dedup_skip"] = True
                ent.metadata = md
                entries_to_write.append(ent)
                fact_ids_built.append(fid)

        # Add TKG vector index entries (hidden from default /search unless explicitly filtered by source).
        if tkg_index_entries:
            entries_to_write.extend(list(tkg_index_entries))

        ver = await store.write(entries_to_write, links=None, upsert=True)
        version_value = ver.value if hasattr(ver, "value") else str(ver)
        completed_at = _now_iso()

        event_ids: List[str] = []
        timeslice_ids: List[str] = []
        fact_ids = list(fact_ids_built)

        if tkg_build is not None:
            try:
                event_ids = [str(x) for x in (tkg_build.graph_ids.get("event_ids") or []) if str(x).strip()]
                ts_id = str(tkg_build.graph_ids.get("timeslice_id") or "").strip()
                if ts_id:
                    timeslice_ids = [ts_id]
            except Exception:
                pass

        # Overwrite cleanup: delete old facts that are no longer present in the new extraction result.
        # IMPORTANT: do it only after we finish the new write path, otherwise a failed run could delete data.
        if old_fact_ids:
            new_set = {str(x) for x in fact_ids if str(x).strip()}
            to_delete = [fid for fid in old_fact_ids if fid not in new_set]
            trace["overwrite_delete_candidates"] = len(to_delete)
            for fid in to_delete:
                await store.delete(str(fid), soft=False, reason="session_write.overwrite_existing")
                deleted_fact_ids += 1
            trace["overwrite_deleted_fact_ids"] = deleted_fact_ids

        marker_done = _make_marker_entry(
            marker_id=marker_id,
            tenant_id=str(tenant_id),
            user_tokens=user_tokens_norm,
            memory_domain=str(memory_domain),
            session_id=str(session_id),
            status="completed",
            overwrite_existing=overwrite_existing,
            event_ids=event_ids,
            timeslice_ids=timeslice_ids,
            fact_ids=fact_ids,
            written_links=0,
            version=str(version_value),
            error_reason=None,
            started_at=started_at,
            completed_at=completed_at,
        )
        try:
            await store.write([marker_done], links=None, upsert=True)
        except Exception as e:
            trace["marker_write_completed_error"] = str(e)[:200]

        return SessionWriteResult(
            status="ok",
            session_id=str(session_id),
            version=str(version_value),
            marker_id=marker_id,
            written_entries=len(entries_to_write),
            written_links=0,
            deleted_fact_ids=deleted_fact_ids,
            trace=trace,
        ).__dict__
    except Exception as e:
        # Best-effort: mark failed (no rollback of already written events by default).
        try:
            marker_failed = _make_marker_entry(
                marker_id=marker_id,
                tenant_id=str(tenant_id),
                user_tokens=user_tokens_norm,
                memory_domain=str(memory_domain),
                session_id=str(session_id),
                status="failed",
                overwrite_existing=overwrite_existing,
                event_ids=[],
                timeslice_ids=[],
                fact_ids=[],
                written_links=0,
                version=None,
                error_reason=str(e),
                started_at=started_at,
                completed_at=None,
            )
            await store.write([marker_failed], links=None, upsert=True)
        except Exception as e2:
            trace["marker_write_failed_error"] = str(e2)[:200]

        return SessionWriteResult(
            status="failed",
            session_id=str(session_id),
            version=None,
            marker_id=marker_id,
            written_entries=0,
            written_links=0,
            deleted_fact_ids=deleted_fact_ids,
            trace={**trace, "error": str(e)},
        ).__dict__
