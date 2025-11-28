from __future__ import annotations

from typing import Iterable, List, Optional, Dict

from modules.memory.contracts.graph_models import (
    Evidence,
    Entity,
    Event,
    GraphEdge,
    GraphUpsertRequest,
    MediaSegment,
    Place,
)
from modules.memory.infra.neo4j_store import Neo4jStore


class GraphValidationError(ValueError):
    """Raised when graph input violates schema-level invariants."""


class GraphService:
    """Thin orchestration layer for TKG Graph v0.1.

    - Enforces tenant/time invariants before delegating to Neo4jStore.
    - Provides minimal query helpers for segments and entity timelines.
    """

    def __init__(self, store: Neo4jStore):
        self.store = store

    # --- write paths ---
    async def upsert(self, req: GraphUpsertRequest) -> None:
        self._ensure_same_tenant(req)
        self._validate_segments(req.segments)
        await self.store.upsert_graph_v0(
            segments=req.segments,
            evidences=req.evidences,
            entities=req.entities,
            events=req.events,
            places=req.places,
            edges=req.edges,
        )

    # --- read paths ---
    async def list_segments(
        self,
        *,
        tenant_id: str,
        source_id: Optional[str] = None,
        start: Optional[float] = None,
        end: Optional[float] = None,
        modality: Optional[str] = None,
        limit: int = 200,
    ) -> list[dict]:
        return await self.store.query_segments_by_time(
            tenant_id=tenant_id,
            source_id=source_id,
            start=start,
            end=end,
            modality=modality,
            limit=limit,
        )

    async def entity_timeline(
        self,
        *,
        tenant_id: str,
        entity_id: str,
        limit: int = 200,
    ) -> list[dict]:
        return await self.store.query_entity_timeline(
            tenant_id=tenant_id,
            entity_id=entity_id,
            limit=limit,
        )

    async def list_events(
        self,
        *,
        tenant_id: str,
        segment_id: Optional[str] = None,
        entity_id: Optional[str] = None,
        place_id: Optional[str] = None,
        source_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]:
        return await self.store.query_events(
            tenant_id=tenant_id,
            segment_id=segment_id,
            entity_id=entity_id,
            place_id=place_id,
            source_id=source_id,
            limit=limit,
        )

    async def list_places(
        self,
        *,
        tenant_id: str,
        name: Optional[str] = None,
        segment_id: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]:
        return await self.store.query_places(
            tenant_id=tenant_id,
            name=name,
            segment_id=segment_id,
            limit=limit,
        )

    async def event_detail(
        self,
        *,
        tenant_id: str,
        event_id: str,
    ) -> dict:
        return await self.store.query_event_detail(
            tenant_id=tenant_id,
            event_id=event_id,
        )

    async def place_detail(
        self,
        *,
        tenant_id: str,
        place_id: str,
    ) -> dict:
        return await self.store.query_place_detail(
            tenant_id=tenant_id,
            place_id=place_id,
        )

    # --- validation helpers ---
    def _ensure_same_tenant(self, req: GraphUpsertRequest) -> None:
        tenants = []
        for seq in (
            req.segments,
            req.evidences,
            req.entities,
            req.events,
            req.places,
            req.edges,
        ):
            for item in seq:
                tenants.append(getattr(item, "tenant_id", None))
        tenants = [t for t in tenants if t is not None]
        if tenants:
            base = tenants[0]
            if any(t != base for t in tenants):
                raise GraphValidationError("tenant_id must be identical across all nodes/edges in one request")

    def _validate_segments(self, segments: Iterable[MediaSegment]) -> None:
        for seg in segments:
            if seg.t_media_end <= seg.t_media_start:
                raise GraphValidationError("segment end must be greater than start")


__all__ = ["GraphService", "GraphValidationError"]
