from __future__ import annotations

import asyncio
import os
import re
from typing import Any, Awaitable, Callable, Dict, List, Optional, Protocol, Tuple

from modules.memory.application.graph_service import GraphService


Resolution = Dict[str, Any]
SemanticEventCandidatesFn = Callable[..., Awaitable[Tuple[List[str], Resolution, Dict[str, Any]]]]


class _Breaker(Protocol):
    def allow(self) -> Tuple[bool, int]:
        ...

    def record_success(self) -> None:
        ...

    def record_failure(self) -> None:
        ...


def _dedup_str_list(items: List[str]) -> List[str]:
    seen: set[str] = set()
    out: List[str] = []
    for it in items:
        if not it:
            continue
        if it in seen:
            continue
        seen.add(it)
        out.append(it)
    return out


def _entity_text_extract_enabled() -> bool:
    val = str(os.getenv("MEMORY_ENTITY_TEXT_EXTRACT_ENABLED", "")).strip().lower()
    return val in {"1", "true", "yes", "on"}


def _entity_pronoun_guard_enabled() -> bool:
    val = str(os.getenv("MEMORY_ENTITY_PRONOUN_GUARD", "")).strip().lower()
    return val in {"1", "true", "yes", "on"}


_PRONOUN_TOKENS = {
    "user",
    "unknown",
    "someone",
    "he",
    "she",
    "they",
    "him",
    "her",
    "them",
    "his",
    "hers",
    "their",
    "theirs",
}


def _looks_like_pronoun(text: str) -> bool:
    return str(text or "").strip().lower() in _PRONOUN_TOKENS


def _extract_entity_name_candidates(text: str) -> List[str]:
    text = str(text or "").strip()
    if not text:
        return []
    candidates: List[str] = []
    # Name: utterance
    m = re.match(r"^\s*([^:：]{1,32})[:：]", text)
    if m:
        candidates.append(m.group(1).strip())
    # English proper names (up to 3 tokens)
    for match in re.finditer(r"\b([A-Z][a-z]+(?:\s+[A-Z][a-z]+){0,2})\b", text):
        candidates.append(match.group(1).strip())
    # Chinese name-like tokens (2-4 chars)
    stop = {"我们", "你们", "你我", "他们", "她们", "大家", "同事", "客户", "朋友", "公司", "团队", "部门", "项目"}
    for match in re.finditer(r"([\u4e00-\u9fff]{2,4})", text):
        name = match.group(1)
        if name in stop:
            continue
        candidates.append(name)
    candidates = [c for c in candidates if 1 < len(c) <= 32]
    return _dedup_str_list(candidates)


async def _pick_event_id_from_candidates(
    *,
    graph_svc: GraphService,
    tenant_id: str,
    candidate_ids: List[str],
    user_tokens: List[str],
    memory_domain: str,
) -> Optional[str]:
    if not candidate_ids:
        return None
    events = await graph_svc.list_events_by_ids(
        tenant_id=str(tenant_id),
        event_ids=list(candidate_ids),
        user_ids=list(user_tokens) if user_tokens else None,
        memory_domain=str(memory_domain or "dialog"),
        limit=max(1, len(candidate_ids)),
    )
    if not events:
        return candidate_ids[0]
    by_id: Dict[str, str] = {}
    for ev in events:
        eid = str(ev.get("id") or "").strip()
        if eid:
            by_id.setdefault(eid, eid)
        logical_id = str(ev.get("logical_event_id") or "").strip()
        if logical_id and eid:
            by_id.setdefault(logical_id, eid)
        elif logical_id:
            by_id.setdefault(logical_id, logical_id)
    for cid in candidate_ids:
        mapped = by_id.get(cid)
        if mapped:
            return mapped
    return str(events[0].get("id") or candidate_ids[0])


class SemanticResolver:
    def __init__(
        self,
        *,
        graph_svc: GraphService,
        semantic_event_candidates: SemanticEventCandidatesFn,
        graph_timeout_s: Optional[float] = None,
        graph_breaker: Optional[_Breaker] = None,
        on_breaker_short: Optional[Callable[[int], None]] = None,
    ) -> None:
        self._graph_svc = graph_svc
        self._semantic_event_candidates = semantic_event_candidates
        self._graph_timeout_s = graph_timeout_s
        self._graph_breaker = graph_breaker
        self._on_breaker_short = on_breaker_short

    async def resolve_event_id(
        self,
        *,
        tenant_id: str,
        event_id: Optional[str],
        event_text: Optional[str],
        user_tokens: List[str],
        memory_domain: str,
        complex_search: bool,
        topk: int = 5,
    ) -> Tuple[Optional[str], Resolution]:
        if event_id:
            return str(event_id), {"mode": "provided", "resolved_id": str(event_id)}
        text = str(event_text or "").strip()
        if not text:
            return None, {"mode": "missing", "resolved_id": None}
        if complex_search:
            if self._graph_breaker is not None:
                allowed, retry_after = self._graph_breaker.allow()
                if not allowed:
                    if self._on_breaker_short is not None:
                        self._on_breaker_short(retry_after)
                    return None, {
                        "mode": "graph_search",
                        "input_text": text,
                        "resolved_id": None,
                        "candidates": [],
                        "error": "circuit_breaker_open",
                        "retry_after": int(max(1, retry_after)),
                    }
            try:
                if self._graph_timeout_s is not None:
                    graph_res = await asyncio.wait_for(
                        self._graph_svc.search_events_v1(
                            tenant_id=str(tenant_id),
                            query=text,
                            topk=max(1, int(topk)),
                            include_evidence=False,
                            user_ids=list(user_tokens) if user_tokens else None,
                            memory_domain=str(memory_domain or "dialog"),
                        ),
                        timeout=self._graph_timeout_s,
                    )
                else:
                    graph_res = await self._graph_svc.search_events_v1(
                        tenant_id=str(tenant_id),
                        query=text,
                        topk=max(1, int(topk)),
                        include_evidence=False,
                        user_ids=list(user_tokens) if user_tokens else None,
                        memory_domain=str(memory_domain or "dialog"),
                    )
                if self._graph_breaker is not None:
                    self._graph_breaker.record_success()
            except asyncio.TimeoutError:
                if self._graph_breaker is not None:
                    self._graph_breaker.record_failure()
                return None, {
                    "mode": "graph_search",
                    "input_text": text,
                    "resolved_id": None,
                    "candidates": [],
                    "error": "timeout",
                }
            except Exception:
                if self._graph_breaker is not None:
                    self._graph_breaker.record_failure()
                raise
            items = list((graph_res or {}).get("items") or [])
            graph_candidates = [
                str(it.get("event_id") or it.get("id") or "").strip()
                for it in items
                if str(it.get("event_id") or it.get("id") or "").strip()
            ]
            graph_candidates = _dedup_str_list(graph_candidates)
            if graph_candidates:
                resolution = {
                    "mode": "graph_search",
                    "input_text": text,
                    "resolved_id": graph_candidates[0],
                    "candidates": graph_candidates,
                }
                resolved = await _pick_event_id_from_candidates(
                    graph_svc=self._graph_svc,
                    tenant_id=tenant_id,
                    candidate_ids=graph_candidates,
                    user_tokens=user_tokens,
                    memory_domain=memory_domain,
                )
                if resolved:
                    resolution["resolved_id"] = resolved
                return resolved, resolution

            candidates, resolution, _raw = await self._semantic_event_candidates(
                tenant_id=tenant_id,
                user_tokens=user_tokens,
                memory_domain=memory_domain,
                query=text,
                topk=topk,
            )
            if isinstance(resolution, dict):
                resolution.setdefault("mode", "semantic_search")
                resolution.setdefault("input_text", text)
                resolution["fallback_from"] = "graph_search"
            resolved = await _pick_event_id_from_candidates(
                graph_svc=self._graph_svc,
                tenant_id=tenant_id,
                candidate_ids=candidates,
                user_tokens=user_tokens,
                memory_domain=memory_domain,
            )
            if resolved and isinstance(resolution, dict):
                resolution["resolved_id"] = resolved
            return resolved, resolution

        if self._graph_breaker is not None:
            allowed, retry_after = self._graph_breaker.allow()
            if not allowed:
                if self._on_breaker_short is not None:
                    self._on_breaker_short(retry_after)
                return None, {
                    "mode": "graph_search",
                    "input_text": text,
                    "resolved_id": None,
                    "candidates": [],
                    "error": "circuit_breaker_open",
                    "retry_after": int(max(1, retry_after)),
                }
        try:
            if self._graph_timeout_s is not None:
                res = await asyncio.wait_for(
                    self._graph_svc.search_events_v1(
                        tenant_id=str(tenant_id),
                        query=text,
                        topk=max(1, int(topk)),
                        include_evidence=False,
                        user_ids=list(user_tokens) if user_tokens else None,
                        memory_domain=str(memory_domain or "dialog"),
                    ),
                    timeout=self._graph_timeout_s,
                )
            else:
                res = await self._graph_svc.search_events_v1(
                    tenant_id=str(tenant_id),
                    query=text,
                    topk=max(1, int(topk)),
                    include_evidence=False,
                    user_ids=list(user_tokens) if user_tokens else None,
                    memory_domain=str(memory_domain or "dialog"),
                )
            if self._graph_breaker is not None:
                self._graph_breaker.record_success()
        except asyncio.TimeoutError:
            if self._graph_breaker is not None:
                self._graph_breaker.record_failure()
            return None, {
                "mode": "graph_search",
                "input_text": text,
                "resolved_id": None,
                "candidates": [],
                "error": "timeout",
            }
        except Exception:
            if self._graph_breaker is not None:
                self._graph_breaker.record_failure()
            raise
        items = list((res or {}).get("items") or [])
        candidates = [str(it.get("event_id") or "").strip() for it in items if str(it.get("event_id") or "").strip()]
        candidates = _dedup_str_list(candidates)
        resolution = {
            "mode": "graph_search",
            "input_text": text,
            "resolved_id": candidates[0] if candidates else None,
            "candidates": candidates,
        }
        return resolution.get("resolved_id"), resolution

    async def resolve_entity_id(
        self,
        *,
        tenant_id: str,
        entity_id: Optional[str],
        entity_text: Optional[str],
        user_tokens: List[str],
        memory_domain: str,
        complex_search: bool,
        topk: int = 5,
    ) -> Tuple[Optional[str], Resolution]:
        if entity_id:
            return str(entity_id), {"mode": "provided", "resolved_id": str(entity_id)}
        text = str(entity_text or "").strip()
        if not text:
            return None, {"mode": "missing", "resolved_id": None}
        extracted_candidates: List[str] = []
        if _entity_text_extract_enabled():
            extracted_candidates = _extract_entity_name_candidates(text)
            if extracted_candidates and (len(text) > 24 or " " in text):
                for cand in extracted_candidates:
                    hits = await self._graph_svc.resolve_entities(
                        tenant_id=str(tenant_id),
                        name=cand,
                        limit=max(1, int(topk)),
                    )
                    cand_ids = [str(h.get("entity_id") or "").strip() for h in hits if str(h.get("entity_id") or "").strip()]
                    cand_ids = _dedup_str_list(cand_ids)
                    if cand_ids:
                        return cand_ids[0], {
                            "mode": "entities_resolve_extracted",
                            "input_text": text,
                            "resolved_id": cand_ids[0],
                            "candidates": cand_ids,
                            "extracted_candidates": extracted_candidates,
                        }
        if _entity_pronoun_guard_enabled() and _looks_like_pronoun(text):
            hits = []
        else:
            hits = await self._graph_svc.resolve_entities(
                tenant_id=str(tenant_id),
                name=text,
                limit=max(1, int(topk)),
            )
        candidates = [str(h.get("entity_id") or "").strip() for h in hits if str(h.get("entity_id") or "").strip()]
        candidates = _dedup_str_list(candidates)
        if candidates:
            resolution = {
                "mode": "entities_resolve",
                "input_text": text,
                "resolved_id": candidates[0],
                "candidates": candidates,
            }
            if extracted_candidates:
                resolution["extracted_candidates"] = extracted_candidates
            return candidates[0], resolution
        if not complex_search:
            resolution = {
                "mode": "entities_resolve",
                "input_text": text,
                "resolved_id": None,
                "candidates": [],
            }
            if extracted_candidates:
                resolution["extracted_candidates"] = extracted_candidates
            return None, resolution

        event_candidates, event_resolution, _raw = await self._semantic_event_candidates(
            tenant_id=tenant_id,
            user_tokens=user_tokens,
            memory_domain=memory_domain,
            query=text,
            topk=topk,
        )
        resolution: Resolution = {
            "mode": "semantic_search",
            "input_text": text,
            "resolved_id": None,
            "candidates": [],
            "event_candidates": event_candidates,
        }
        if extracted_candidates:
            resolution["extracted_candidates"] = extracted_candidates
        if event_resolution.get("error"):
            resolution["error"] = event_resolution.get("error")
        if not event_candidates:
            return None, resolution

        events = await self._graph_svc.list_events_by_ids(
            tenant_id=str(tenant_id),
            event_ids=list(event_candidates),
            user_ids=list(user_tokens) if user_tokens else None,
            memory_domain=str(memory_domain or "dialog"),
            limit=max(1, int(topk) * 4),
        )
        entity_counts: Dict[str, int] = {}
        for ev in events:
            for eid in (ev.get("entity_ids") or []):
                if not eid:
                    continue
                entity_counts[str(eid)] = entity_counts.get(str(eid), 0) + 1
        if not entity_counts:
            return None, resolution

        entity_ids = list(entity_counts.keys())
        entity_details = await self._graph_svc.list_entities_by_ids(
            tenant_id=str(tenant_id),
            entity_ids=entity_ids,
            user_ids=list(user_tokens) if user_tokens else None,
            memory_domain=str(memory_domain or "dialog"),
            limit=max(1, len(entity_ids)),
        )
        entity_by_id = {str(e.get("id") or ""): e for e in entity_details if str(e.get("id") or "")}
        ranked = sorted(entity_counts.items(), key=lambda x: (-x[1], x[0]))
        candidates = []
        for eid, _cnt in ranked:
            ent = entity_by_id.get(str(eid))
            name = str(ent.get("name") or ent.get("manual_name") or ent.get("cluster_label") or "").strip() if ent else ""
            candidates.append({"entity_id": str(eid), "name": name})
            if len(candidates) >= max(1, int(topk)):
                break
        if candidates:
            resolution["resolved_id"] = candidates[0].get("entity_id")
            resolution["candidates"] = candidates
            return str(candidates[0].get("entity_id")), resolution
        return None, resolution
