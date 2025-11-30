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
    TimeSlice,
)
from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.infra.equiv_store import EquivStore


class GraphValidationError(ValueError):
    """Raised when graph input violates schema-level invariants."""


class GraphService:
    """Thin orchestration layer for TKG Graph v0.1.

    - Enforces tenant/time invariants before delegating to Neo4jStore.
    - Provides minimal query helpers for segments and entity timelines.
    """

    def __init__(self, store: Neo4jStore):
        self.store = store
        self.equiv_store = EquivStore(store)

    # --- write paths ---
    async def upsert(self, req: GraphUpsertRequest) -> None:
        self._ensure_same_tenant(req)
        self._validate_segments(req.segments)
        self._validate_time_slices(req.time_slices)
        await self.store.upsert_graph_v0(
            segments=req.segments,
            evidences=req.evidences,
            utterances=getattr(req, "utterances", []),
            entities=req.entities,
            events=req.events,
            places=req.places,
            time_slices=req.time_slices,
            regions=getattr(req, "regions", []),
            states=getattr(req, "states", []),
            knowledge=getattr(req, "knowledge", []),
            pending_equivs=getattr(req, "pending_equivs", []),
            edges=req.edges,
        )
        if getattr(req, "pending_equivs", []):
            self.equiv_store.upsert_pending(tenant_id=req.pending_equivs[0].tenant_id, records=req.pending_equivs)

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
        relation: Optional[str] = None,
        layer: Optional[str] = None,
        status: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]:
        return await self.store.query_events(
            tenant_id=tenant_id,
            segment_id=segment_id,
            entity_id=entity_id,
            place_id=place_id,
            source_id=source_id,
            relation=relation,
            layer=layer,
            status=status,
            limit=limit,
        )

    async def list_places(
        self,
        *,
        tenant_id: str,
        name: Optional[str] = None,
        segment_id: Optional[str] = None,
        covers_timeslice: Optional[str] = None,
        limit: int = 100,
    ) -> list[dict]:
        return await self.store.query_places(
            tenant_id=tenant_id,
            name=name,
            segment_id=segment_id,
            covers_timeslice=covers_timeslice,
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

    async def list_time_slices(
        self,
        *,
        tenant_id: str,
        kind: Optional[str] = None,
        covers_segment: Optional[str] = None,
        covers_event: Optional[str] = None,
        limit: int = 200,
    ) -> list[dict]:
        return await self.store.query_time_slices(
            tenant_id=tenant_id,
            kind=kind,
            covers_segment=covers_segment,
            covers_event=covers_event,
            limit=limit,
        )

    async def build_event_relations(
        self,
        *,
        tenant_id: str,
        source_id: Optional[str] = None,
        place_id: Optional[str] = None,
        limit: int = 1000,
        create_causes: bool = True,
    ) -> dict:
        return await self.store.build_event_relations(
            tenant_id=tenant_id,
            source_id=source_id,
            place_id=place_id,
            limit=limit,
            create_causes=create_causes,
        )

    async def build_time_slices_from_segments(
        self,
        *,
        tenant_id: str,
        window_seconds: float = 3600.0,
        source_id: Optional[str] = None,
        modality: Optional[str] = None,
        modes: Optional[list[str]] = None,
    ) -> dict:
        return await self.store.build_time_slices_from_segments(
            tenant_id=tenant_id,
            window_seconds=window_seconds,
            source_id=source_id,
            modality=modality,
            modes=modes,
        )

    async def build_cooccurs_from_timeslices(
        self,
        *,
        tenant_id: str,
        min_weight: float = 1.0,
    ) -> dict:
        return await self.store.build_cooccurs_from_timeslices(tenant_id=tenant_id, min_weight=min_weight)

    # --- validation helpers ---
    def _ensure_same_tenant(self, req: GraphUpsertRequest) -> None:
        tenants: list[str] = []
        for seq in (
            req.segments,
            req.evidences,
            getattr(req, "utterances", []),
            req.entities,
            req.events,
            req.places,
            req.time_slices,
            getattr(req, "regions", []),
            getattr(req, "states", []),
            getattr(req, "knowledge", []),
            getattr(req, "pending_equivs", []),
            req.edges,
        ):
            for item in seq:
                tenants.append(getattr(item, "tenant_id", None))
        tenants = [t for t in tenants if t is not None]
        if not tenants:
            raise GraphValidationError("tenant_id missing on graph payload")
        base = tenants[0]
        if any(t != base for t in tenants):
            raise GraphValidationError("tenant_id must be identical across all nodes/edges in one request")

    def _validate_segments(self, segments: Iterable[MediaSegment]) -> None:
        for seg in segments:
            if seg.t_media_end <= seg.t_media_start:
                raise GraphValidationError("segment end must be greater than start")

    def _validate_time_slices(self, slices: Iterable[TimeSlice]) -> None:
        for sl in slices:
            if sl.t_media_start is not None and sl.t_media_end is not None:
                if float(sl.t_media_end) <= float(sl.t_media_start):
                    raise GraphValidationError("timeslice media end must be greater than start")
            if sl.t_abs_start is not None and sl.t_abs_end is not None:
                if sl.t_abs_end <= sl.t_abs_start:
                    raise GraphValidationError("timeslice absolute end must be greater than start")


__all__ = ["GraphService", "GraphValidationError"]
