from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from modules.memory.application.graph_service import GraphService


class SemanticService:
    def __init__(self, graph: GraphService) -> None:
        self._graph = graph

    def _normalize_user_tokens(self, user_tokens: Optional[List[str]], tenant_id: str) -> List[str]:
        tokens = [str(x).strip() for x in (user_tokens or []) if str(x).strip()]
        if not tokens and tenant_id:
            tokens = [f"u:{tenant_id}"]
        if not tokens:
            raise ValueError("user_tokens must be non-empty")
        # de-dup while preserving order
        seen: set[str] = set()
        out: List[str] = []
        for t in tokens:
            if t in seen:
                continue
            seen.add(t)
            out.append(t)
        return out

    def _normalize_domain(self, memory_domain: Optional[str]) -> str:
        return str(memory_domain or "dialog").strip() or "dialog"

    def _parse_dt(self, val: Any) -> Optional[datetime]:
        if val is None:
            return None
        if isinstance(val, datetime):
            return val
        try:
            s = str(val).strip()
            if not s:
                return None
            s = s.replace("Z", "+00:00")
            dt = datetime.fromisoformat(s)
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt
        except Exception:
            return None

    async def explain_event(
        self,
        *,
        tenant_id: str,
        event_id: str,
        user_tokens: Optional[List[str]] = None,
        memory_domain: Optional[str] = None,
        max_evidence: int = 5,
        include_knowledge: bool = True,
    ) -> Dict[str, Any]:
        user_ids = self._normalize_user_tokens(user_tokens, tenant_id)
        domain = self._normalize_domain(memory_domain)
        res = await self._graph.explain_event_evidence(
            tenant_id=str(tenant_id),
            event_id=str(event_id),
            user_ids=user_ids,
            memory_domain=domain,
        )
        evidences = list(res.get("evidences") or [])
        utterances = list(res.get("utterances") or [])
        if max_evidence >= 0:
            evidences = evidences[:max_evidence]
            utterances = utterances[:max_evidence]
        out = dict(res)
        out["event_id"] = str(event_id)
        out["evidences"] = evidences
        out["utterances"] = utterances
        if not include_knowledge:
            out["knowledge"] = []
        return out

    async def topic_timeline(
        self,
        *,
        tenant_id: str,
        topic: str,
        user_tokens: Optional[List[str]] = None,
        memory_domain: Optional[str] = None,
        limit: int = 20,
    ) -> Dict[str, Any]:
        user_ids = self._normalize_user_tokens(user_tokens, tenant_id)
        domain = self._normalize_domain(memory_domain)
        items = await self._graph.list_events(
            tenant_id=str(tenant_id),
            topic_id=str(topic),
            user_ids=user_ids,
            memory_domain=domain,
            limit=int(limit),
        )
        timeline: List[Dict[str, Any]] = []
        last_dt: Optional[datetime] = None
        for ev in items:
            t_abs_start = ev.get("t_abs_start")
            dt = self._parse_dt(t_abs_start)
            if dt and (last_dt is None or dt > last_dt):
                last_dt = dt
            timeline.append(
                {
                    "event_id": ev.get("id"),
                    "summary": ev.get("summary"),
                    "t_abs_start": t_abs_start,
                    "t_abs_end": ev.get("t_abs_end"),
                    "event_type": ev.get("event_type"),
                    "importance": ev.get("importance"),
                }
            )
        return {
            "topic": str(topic),
            "count": len(timeline),
            "last_update": last_dt.isoformat() if last_dt else None,
            "timeline": timeline,
        }

    async def relations(
        self,
        *,
        tenant_id: str,
        entity_id: str,
        other_entity_id: Optional[str] = None,
        user_tokens: Optional[List[str]] = None,
        memory_domain: Optional[str] = None,
        max_hops: int = 2,
        neighbor_cap_per_seed: int = 10,
        rel_whitelist: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        user_ids = self._normalize_user_tokens(user_tokens, tenant_id)
        domain = self._normalize_domain(memory_domain)
        first_meeting = None
        if other_entity_id:
            first_meeting = await self._graph.explain_first_meeting(
                tenant_id=str(tenant_id),
                me_id=str(entity_id),
                other_id=str(other_entity_id),
                user_ids=user_ids,
                memory_domain=domain,
            )
        neighbors = await self._graph.store.expand_neighbors(
            [str(entity_id)],
            rel_whitelist=list(rel_whitelist or []),
            max_hops=int(max_hops),
            neighbor_cap_per_seed=int(neighbor_cap_per_seed),
            user_ids=user_ids,
            memory_domain=domain,
        )
        return {
            "entity_id": str(entity_id),
            "other_entity_id": str(other_entity_id) if other_entity_id else None,
            "first_meeting": first_meeting,
            "neighbors": neighbors,
        }

    async def quotes(
        self,
        *,
        tenant_id: str,
        entity_id: str,
        user_tokens: Optional[List[str]] = None,
        memory_domain: Optional[str] = None,
        limit: int = 10,
    ) -> Dict[str, Any]:
        user_ids = self._normalize_user_tokens(user_tokens, tenant_id)
        domain = self._normalize_domain(memory_domain)
        items = await self._graph.entity_timeline(
            tenant_id=str(tenant_id),
            entity_id=str(entity_id),
            user_ids=user_ids,
            memory_domain=domain,
            limit=int(limit),
        )
        quotes: List[Dict[str, Any]] = []
        for it in items:
            text = it.get("raw_text") or ""
            if not str(text).strip():
                continue
            quotes.append(
                {
                    "text": text,
                    "utterance_id": it.get("utterance_id"),
                    "segment_id": it.get("segment_id"),
                    "t_media_start": it.get("t_media_start"),
                    "t_media_end": it.get("t_media_end"),
                    "speaker_track_id": it.get("speaker_track_id"),
                }
            )
            if len(quotes) >= int(limit):
                break
        return {"entity_id": str(entity_id), "quotes": quotes}

    async def entity_profile(
        self,
        *,
        tenant_id: str,
        entity: Optional[str] = None,
        entity_id: Optional[str] = None,
        entity_type: Optional[str] = None,
        user_tokens: Optional[List[str]] = None,
        memory_domain: Optional[str] = None,
        limit_events: int = 20,
    ) -> Dict[str, Any]:
        user_ids = self._normalize_user_tokens(user_tokens, tenant_id)
        domain = self._normalize_domain(memory_domain)
        resolved = None
        if entity_id:
            resolved = {"id": str(entity_id)}
        elif entity:
            candidates = await self._graph.resolve_entities(
                tenant_id=str(tenant_id),
                name=str(entity),
                entity_type=(str(entity_type) if entity_type else None),
                user_ids=user_ids,
                memory_domain=domain,
                limit=1,
            )
            resolved = candidates[0] if candidates else None
        if resolved and resolved.get("id") is None and resolved.get("entity_id"):
            resolved["id"] = resolved.get("entity_id")
        if not resolved:
            return {"entity": None, "facts": [], "recent_events": []}
        eid = str(resolved.get("id") or resolved.get("entity_id") or entity_id or "")
        events = await self._graph.list_events(
            tenant_id=str(tenant_id),
            entity_id=eid,
            user_ids=user_ids,
            memory_domain=domain,
            limit=int(limit_events),
        )
        recent_events = []
        for ev in events:
            recent_events.append(
                {
                    "event_id": ev.get("id"),
                    "summary": ev.get("summary"),
                    "t_abs_start": ev.get("t_abs_start"),
                }
            )
        return {
            "entity": resolved,
            "recent_events": recent_events,
            "mentions_count": len(events),
        }

    async def time_since(
        self,
        *,
        tenant_id: str,
        topic: str,
        user_tokens: Optional[List[str]] = None,
        memory_domain: Optional[str] = None,
        limit: int = 50,
    ) -> Dict[str, Any]:
        user_ids = self._normalize_user_tokens(user_tokens, tenant_id)
        domain = self._normalize_domain(memory_domain)
        events = await self._graph.list_events(
            tenant_id=str(tenant_id),
            topic_id=str(topic),
            user_ids=user_ids,
            memory_domain=domain,
            limit=int(limit),
        )
        last_dt: Optional[datetime] = None
        last_event = None
        for ev in events:
            dt = self._parse_dt(ev.get("t_abs_start") or ev.get("t_abs_end"))
            if dt and (last_dt is None or dt > last_dt):
                last_dt = dt
                last_event = ev
        days_ago = None
        if last_dt is not None:
            now = datetime.now(timezone.utc)
            days_ago = int((now - last_dt).total_seconds() // 86400)
        return {
            "topic": str(topic),
            "last_event": {
                "event_id": (last_event or {}).get("id"),
                "summary": (last_event or {}).get("summary"),
                "t_abs_start": (last_event or {}).get("t_abs_start"),
            }
            if last_event
            else None,
            "days_ago": days_ago,
            "mentions_count": len(events),
        }


__all__ = ["SemanticService"]
