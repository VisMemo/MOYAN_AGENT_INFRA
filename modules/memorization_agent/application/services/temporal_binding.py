from __future__ import annotations

from typing import Dict, List, Tuple

from modules.memory.contracts.graph_models import GraphEdge as GEdge
from modules.memory.contracts.graph_models import MediaSegment as GMediaSegment
from modules.memory.contracts.graph_models import TimeSlice as GTimeSlice
from modules.memory.contracts.graph_models import UtteranceEvidence as GUtterance


def build_timeslices_and_temporal_edges(
    *,
    tenant_id: str,
    slice_source: str,
    segments: List[GMediaSegment],
    utterances: List[GUtterance],
) -> Tuple[List[GTimeSlice], List[GEdge]]:
    """Build TimeSlice nodes and time-binding edges (v1.0).

    - One root TimeSlice per source: `<slice_source>#ts_all`
    - One per segment TimeSlice: `<segment_id>#ts` (parent=ts_all)
    - Edges:
      - TimeSlice -> MediaSegment : COVERS_SEGMENT
      - TimeSlice -> UtteranceEvidence : TEMPORALLY_CONTAINS
    """

    if not segments:
        return [], []

    ts_start = min(s.t_media_start for s in segments)
    ts_end = max(s.t_media_end for s in segments)
    ts_all_id = f"{slice_source}#ts_all"
    time_slices: List[GTimeSlice] = [
        GTimeSlice(
            id=ts_all_id,
            tenant_id=tenant_id,
            kind="media",
            t_media_start=ts_start,
            t_media_end=ts_end,
            time_origin="media",
        )
    ]

    edges: List[GEdge] = []
    edge_keys: set[tuple[str, str, str]] = set()

    def _add_edge(edge: GEdge) -> None:
        if edge.tenant_id is None:
            edge.tenant_id = tenant_id
        k = (edge.src_id, edge.dst_id, edge.rel_type)
        if k in edge_keys:
            return
        edges.append(edge)
        edge_keys.add(k)

    # segment_id -> utterance ids
    seg_to_utts: Dict[str, List[str]] = {}
    for utt in utterances:
        sid = getattr(utt, "segment_id", None)
        if sid:
            seg_to_utts.setdefault(str(sid), []).append(str(utt.id))

    for seg in segments:
        _add_edge(
            GEdge(
                src_id=ts_all_id,
                dst_id=seg.id,
                rel_type="COVERS_SEGMENT",
                tenant_id=tenant_id,
                src_type="TimeSlice",
                dst_type="MediaSegment",
                layer="fact",
            )
        )
        ts_seg_id = f"{seg.id}#ts"
        time_slices.append(
            GTimeSlice(
                id=ts_seg_id,
                tenant_id=tenant_id,
                kind="segment",
                t_media_start=seg.t_media_start,
                t_media_end=seg.t_media_end,
                time_origin="media",
                parent_id=ts_all_id,
            )
        )
        _add_edge(
            GEdge(
                src_id=ts_seg_id,
                dst_id=seg.id,
                rel_type="COVERS_SEGMENT",
                tenant_id=tenant_id,
                src_type="TimeSlice",
                dst_type="MediaSegment",
                layer="fact",
            )
        )
        for utt_id in seg_to_utts.get(seg.id, []):
            _add_edge(
                GEdge(
                    src_id=ts_seg_id,
                    dst_id=utt_id,
                    rel_type="TEMPORALLY_CONTAINS",
                    tenant_id=tenant_id,
                    src_type="TimeSlice",
                    dst_type="UtteranceEvidence",
                    layer="fact",
                    role="time_binding",
                    weight=1.0,
                )
            )

    return time_slices, edges


__all__ = ["build_timeslices_and_temporal_edges"]

