from __future__ import annotations

from typing import Iterable, Mapping, Sequence

from modules.memory.contracts.graph_models import (
    Evidence as ContractEvidence,
    Entity as ContractEntity,
    GraphEdge as ContractEdge,
    GraphUpsertRequest,
    MediaSegment as ContractSegment,
    PendingEquiv as ContractPendingEquiv,
)
from modules.memorization_agent.domain.models import GraphEntity, GraphEvidence, GraphPendingEquiv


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


def build_graph_upsert(
    *,
    segments: Sequence[Mapping[str, object] | ContractSegment],
    evidences: Sequence[GraphEvidence | ContractEvidence],
    entities: Sequence[GraphEntity],
    edges: Iterable[ContractEdge],
    events: Iterable[object] = (),
    places: Iterable[object] = (),
    pending_equivs: Sequence[GraphPendingEquiv] = (),
    evidence_top_k: int | None = 5,
    confidence_threshold: float = 0.0,
) -> GraphUpsertRequest:
    """Assemble a GraphUpsertRequest with light filtering."""

    seg_models = [_to_contract_segment(s) for s in segments]

    evidences = [ev for ev in evidences if float(getattr(ev, "confidence", 0.0)) >= confidence_threshold]
    evidences.sort(key=lambda e: float(getattr(e, "confidence", 0.0)), reverse=True)
    if evidence_top_k is not None:
        evidences = evidences[: evidence_top_k]

    ev_models = [_to_contract_evidence(ev) for ev in evidences]
    ent_models = [_to_contract_entity(ent) for ent in entities]

    pending_models = [_to_contract_pending(p) for p in pending_equivs]

    return GraphUpsertRequest(
        segments=seg_models,
        evidences=ev_models,
        entities=ent_models,
        events=list(events),
        places=list(places),
        edges=list(edges),
        pending_equivs=pending_models,
    )


__all__ = ["build_graph_upsert"]
