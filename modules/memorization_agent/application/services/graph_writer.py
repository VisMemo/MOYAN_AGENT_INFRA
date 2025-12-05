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
)
from modules.memorization_agent.domain.models import (
    GraphEntity,
    GraphEvent,
    GraphEvidence,
    GraphPendingEquiv,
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
        bbox=ev.bbox,
        offset_in_segment=ev.offset_in_segment,
        text=ev.text,
        subtype=ev.subtype,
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
    )


def build_graph_upsert(
    *,
    segments: Sequence[Mapping[str, object] | ContractSegment],
    evidences: Sequence[GraphEvidence | ContractEvidence],
    entities: Sequence[GraphEntity],
    edges: Iterable[ContractEdge],
    events: Iterable[GraphEvent | ContractEvent | object] = (),
    places: Iterable[object] = (),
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

    return GraphUpsertRequest(
        segments=seg_models,
        evidences=ev_models,
        entities=ent_models,
        events=event_models,
        places=list(places),
        edges=pruned_edges,
        pending_equivs=pending_models,
    )


__all__ = ["build_graph_upsert", "_to_contract_event"]
