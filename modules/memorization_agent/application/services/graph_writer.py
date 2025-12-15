from __future__ import annotations

from typing import Iterable, Mapping, Optional, Sequence

from modules.memory.contracts.graph_models import (
    Evidence as ContractEvidence,
    Entity as ContractEntity,
    Event as ContractEvent,
    GraphEdge as ContractEdge,
    GraphUpsertRequest,
    MediaSegment as ContractSegment,
    PendingEquiv as ContractPendingEquiv,
    UtteranceEvidence as ContractUtterance,
    Place as ContractPlace,
    TimeSlice as ContractTimeSlice,
    SpatioTemporalRegion as ContractRegion,
    State as ContractState,
    Knowledge as ContractKnowledge,
)
from modules.memorization_agent.domain.models import (
    GraphEntity,
    GraphEvent,
    GraphEvidence,
    GraphPendingEquiv,
    GraphUtterance,
    GraphPlace,
    GraphTimeSlice,
    GraphRegion,
    GraphState,
    GraphKnowledge,
)


def _to_contract_segment(seg: Mapping[str, object] | ContractSegment) -> ContractSegment:
    if isinstance(seg, ContractSegment):
        return seg
    return ContractSegment(
        id=str(seg.get("id") or seg.get("segment_id")),
        source_id=str(seg.get("source_id")),
        t_media_start=float(seg.get("t_media_start") or seg.get("start") or 0.0),
        t_media_end=float(seg.get("t_media_end") or seg.get("end") or 0.0),
        modality=str(seg.get("modality") or "video"),
        has_physical_time=bool(seg.get("has_physical_time", False)),
        time_origin=str(seg.get("time_origin") or "media"),
    )


def _to_contract_evidence(ev: GraphEvidence | ContractEvidence) -> ContractEvidence:
    if isinstance(ev, ContractEvidence):
        return ev
    return ContractEvidence(
        id=ev.id,
        source_id=ev.source_id,
        algorithm=ev.algorithm,
        algorithm_version=ev.algorithm_version,
        confidence=float(ev.confidence),
        modality=getattr(ev, "modality", None),
        bbox=ev.bbox,
        offset_in_segment=ev.offset_in_segment,
        text=ev.text,
        subtype=ev.subtype,
        extras=ev.extras or None,
    )


def _to_contract_entity(ent: GraphEntity) -> ContractEntity:
    return ContractEntity(
        id=ent.id,
        type=ent.type,
        cluster_label=ent.label,
        manual_name=ent.name,
    )


def _to_contract_pending(p: GraphPendingEquiv) -> ContractPendingEquiv:
    return ContractPendingEquiv(
        id=p.id,
        entity_id=p.entity_id,
        candidate_id=p.candidate_id,
        evidence_id=p.evidence_id,
        confidence=p.confidence,
    )


def _to_contract_event(
    ev: GraphEvent | ContractEvent,
    tenant_id: Optional[str] = None,
) -> ContractEvent:
    """Convert domain GraphEvent to Memory contract Event.

    Args:
        ev: Domain GraphEvent or already-converted ContractEvent
        tenant_id: Optional tenant ID to attach

    Returns:
        Contract Event model ready for Neo4j upsert
    """
    if isinstance(ev, ContractEvent):
        return ev
    return ContractEvent(
        id=ev.id,
        summary=ev.summary,
        time_origin="media",
        importance=ev.importance,
        t_abs_start=None,  # Media time doesn't map to absolute time
        t_abs_end=None,
        source=ev.source,
        tenant_id=tenant_id,
        # P0-2: VLM structured output fields
        event_type=getattr(ev, "event_type", None),
        action=getattr(ev, "action", None),
        actor_id=getattr(ev, "actor_id", None),
    )


def _to_contract_utterance(u: GraphUtterance) -> ContractUtterance:
    # If already a contract type, return as-is to preserve tenant_id and other metadata
    if isinstance(u, ContractUtterance):
        return u
    return ContractUtterance(
        id=u.id,
        raw_text=u.raw_text,
        t_media_start=u.t_media_start,
        t_media_end=u.t_media_end,
        speaker_track_id=u.speaker_track_id,
        asr_model_version=u.asr_model_version,
        lang=u.lang,
        segment_id=u.segment_id,
        tenant_id=getattr(u, "tenant_id", None),
    )


def _to_contract_place(p: GraphPlace) -> ContractPlace:
    # If already a contract type, return as-is to preserve tenant_id and other metadata
    if isinstance(p, ContractPlace):
        return p
    return ContractPlace(
        id=p.id,
        name=p.name,
        geo_location=p.geo_location,
        floor=p.floor,
        area_type=p.area_type,
        tenant_id=getattr(p, "tenant_id", None),
    )


def _to_contract_timeslice(t: GraphTimeSlice) -> ContractTimeSlice:
    return ContractTimeSlice(
        id=t.id,
        kind=t.kind,
        t_abs_start=t.t_abs_start,
        t_abs_end=t.t_abs_end,
        t_media_start=t.t_media_start,
        t_media_end=t.t_media_end,
        granularity_level=t.granularity_level,
        parent_id=t.parent_id,
    )


def _to_contract_region(r: GraphRegion) -> ContractRegion:
    return ContractRegion(
        id=r.id,
        name=r.name,
        polygon=r.polygon,
        room=r.room,
        region_type=r.region_type,
        parent_id=r.parent_id,
    )


def _to_contract_state(s: GraphState) -> ContractState:
    return ContractState(
        id=s.id,
        subject_id=s.subject_id,
        property=s.property,
        value=s.value,
        valid_from=s.valid_from,
        valid_to=s.valid_to,
    )


def _to_contract_knowledge(k: GraphKnowledge) -> ContractKnowledge:
    return ContractKnowledge(
        id=k.id,
        schema_version=k.schema_version,
        summary=k.summary,
        buckets_meta=k.buckets_meta,
        data=k.data,
        registry_status=k.registry_status,
    )


def build_graph_upsert(
    *,
    segments: Sequence[Mapping[str, object] | ContractSegment],
    evidences: Sequence[GraphEvidence | ContractEvidence],
    entities: Sequence[GraphEntity],
    edges: Iterable[ContractEdge],
    events: Iterable[GraphEvent | ContractEvent | object] = (),
    places: Iterable[GraphPlace | object] = (),
    utterances: Iterable[GraphUtterance] = (),
    time_slices: Iterable[GraphTimeSlice] = (),
    regions: Iterable[GraphRegion] = (),
    states: Iterable[GraphState] = (),
    knowledge: Iterable[GraphKnowledge] = (),
    pending_equivs: Sequence[GraphPendingEquiv] = (),
    evidence_top_k: int | None = 5,
    confidence_threshold: float = 0.0,
    tenant_id: Optional[str] = None,
) -> GraphUpsertRequest:
    """Assemble a GraphUpsertRequest with light filtering.

    Args:
        segments: Media segments to upsert
        evidences: Detection evidences (face, object, voice, etc.)
        entities: Clustered entities
        edges: Relationship edges
        events: Synthesized events (domain GraphEvent or contract Event)
        places: Place/location nodes
        pending_equivs: Pending equivalence relations
        evidence_top_k: Keep top K evidences by confidence (None = all)
        confidence_threshold: Minimum confidence for evidences
        tenant_id: Tenant ID for events conversion

    Returns:
        GraphUpsertRequest ready for Memory service
    """
    seg_models = [_to_contract_segment(s) for s in segments]

    all_evidence_ids = {ev.id for ev in evidences}

    evidences_list = list(evidences)
    evidences_list = [ev for ev in evidences_list if float(getattr(ev, "confidence", 0.0)) >= confidence_threshold]
    evidences_list.sort(key=lambda e: float(getattr(e, "confidence", 0.0)), reverse=True)
    if evidence_top_k is not None:
        evidences_list = evidences_list[:evidence_top_k]

    kept_evidence_ids = {ev.id for ev in evidences_list}
    ev_models = [_to_contract_evidence(ev) for ev in evidences_list]

    filtered_entities: list[GraphEntity] = []
    for ent in entities:
        filtered_entities.append(
            GraphEntity(
                id=ent.id,
                type=ent.type,
                evidence_ids=tuple(eid for eid in ent.evidence_ids if eid in kept_evidence_ids),
                label=ent.label,
                name=ent.name,
            )
        )

    ent_models = [_to_contract_entity(ent) for ent in filtered_entities]

    pending_filtered: list[GraphPendingEquiv] = []
    for p in pending_equivs:
        if p.evidence_id and p.evidence_id not in kept_evidence_ids:
            continue
        pending_filtered.append(p)
    pending_models = [_to_contract_pending(p) for p in pending_filtered]

    pruned_edges: list[ContractEdge] = []
    removed_ev_ids = (all_evidence_ids - kept_evidence_ids) | {
        ev_id for ent in entities for ev_id in ent.evidence_ids if ev_id not in kept_evidence_ids
    }
    for edge in edges:
        src_id = getattr(edge, "src_id", None)
        dst_id = getattr(edge, "dst_id", None)
        if src_id in removed_ev_ids or dst_id in removed_ev_ids:
            continue
        pruned_edges.append(edge)

    # Convert events to contract models
    event_models: list[ContractEvent] = []
    for ev in events:
        if isinstance(ev, (GraphEvent, ContractEvent)):
            event_models.append(_to_contract_event(ev, tenant_id=tenant_id))
        elif hasattr(ev, "id") and hasattr(ev, "summary"):
            # Duck-type compatible object
            event_models.append(
                ContractEvent(
                    id=str(getattr(ev, "id")),
                    summary=str(getattr(ev, "summary", "")),
                    time_origin=str(getattr(ev, "time_origin", "media")),
                    importance=float(getattr(ev, "importance", 0.5)),
                    source=str(getattr(ev, "source", "detection")),
                    tenant_id=tenant_id,
                )
            )

    # Convert new types
    utt_models = [_to_contract_utterance(u) for u in utterances]
    
    place_models: list[ContractPlace] = []
    for p in places:
        if isinstance(p, GraphPlace):
            place_models.append(_to_contract_place(p))
        elif hasattr(p, "id") and hasattr(p, "name"):
            # Duck-type compatible object
            place_models.append(
                ContractPlace(
                    id=str(getattr(p, "id")),
                    name=str(getattr(p, "name")),
                    geo_location=str(getattr(p, "geo_location", "") or ""),
                    floor=str(getattr(p, "floor", "") or ""),
                    area_type=str(getattr(p, "area_type", "") or ""),
                )
            )

    ts_models = [_to_contract_timeslice(t) for t in time_slices]
    reg_models = [_to_contract_region(r) for r in regions]
    state_models = [_to_contract_state(s) for s in states]
    know_models = [_to_contract_knowledge(k) for k in knowledge]

    return GraphUpsertRequest(
        segments=seg_models,
        evidences=ev_models,
        utterances=utt_models,
        entities=ent_models,
        events=event_models,
        places=place_models,
        time_slices=ts_models,
        regions=reg_models,
        states=state_models,
        knowledge=know_models,
        edges=pruned_edges,
        pending_equivs=pending_models,
    )


__all__ = ["build_graph_upsert", "_to_contract_event"]
