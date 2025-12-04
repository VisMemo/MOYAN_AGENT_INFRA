from __future__ import annotations

from typing import Any, Dict, Iterable, List, Sequence, Tuple

from modules.memory import Edge, GraphEvent as GEvent
from modules.memory.contracts.graph_models import GraphEdge
from modules.memorization_agent.domain.models import GraphEntity, GraphEvidence


def build_temporal_edges(
    *,
    videograph: Any,
    node_id_to_entry_id: Dict[int, str],
    node_id_to_clip: Dict[int, Any],
    entries: Iterable[Any],
) -> Tuple[List[Edge], int]:
    """Rebuild temporal_next edges outside of VideoGraphMapper."""

    seqs = getattr(videograph, "event_sequence_by_clip", {}) or {}
    edges: list[Edge] = []
    used: set[tuple[str, str, str]] = set()
    temporal_edge_count = 0

    for seq in seqs.values():
        for i in range(len(seq) - 1):
            a = int(seq[i])
            b = int(seq[i + 1])
            if a in node_id_to_entry_id and b in node_id_to_entry_id:
                src_id = node_id_to_entry_id[a]
                dst_id = node_id_to_entry_id[b]
                key = (src_id, dst_id, "temporal_next")
                if key in used:
                    continue
                edges.append(Edge(src_id=src_id, dst_id=dst_id, rel_type="temporal_next", weight=1.0))
                used.add(key)
                temporal_edge_count += 1

    if temporal_edge_count == 0:
        episodic_by_clip: Dict[Any, List[tuple[int, float]]] = {}
        for entry in entries:
            if getattr(entry, "kind", None) != "episodic":
                continue
            md = getattr(entry, "metadata", {}) or {}
            clip = md.get("clip_id")
            ts = md.get("timestamp")
            if clip is None or ts is None:
                continue
            nid = None
            for k, v in node_id_to_entry_id.items():
                if v == entry.id:
                    nid = k
                    break
            if nid is None:
                continue
            episodic_by_clip.setdefault(clip, []).append((int(nid), float(ts)))

        for seq in episodic_by_clip.values():
            if len(seq) < 2:
                continue
            seq.sort(key=lambda x: x[1])
            for i in range(len(seq) - 1):
                a_id = seq[i][0]
                b_id = seq[i + 1][0]
                if a_id in node_id_to_entry_id and b_id in node_id_to_entry_id:
                    src_id = node_id_to_entry_id[a_id]
                    dst_id = node_id_to_entry_id[b_id]
                    key = (src_id, dst_id, "temporal_next")
                    if key in used:
                        continue
                    edges.append(Edge(src_id=src_id, dst_id=dst_id, rel_type="temporal_next", weight=1.0))
                    used.add(key)
                    temporal_edge_count += 1

        if temporal_edge_count == 0 and episodic_by_clip:
            all_clips = []
            for clip, seq in episodic_by_clip.items():
                if not seq:
                    continue
                seq.sort(key=lambda x: x[1])
                all_clips.append((clip, seq[0]))

            def _clip_key(c: Any) -> tuple[int, Any]:
                try:
                    return (0, int(c))
                except Exception:
                    return (1, str(c))

            all_clips.sort(key=lambda x: _clip_key(x[0]))
            for i in range(len(all_clips) - 1):
                (clip_a, (nid_a, _tsa)) = all_clips[i]
                (clip_b, (nid_b, _tsb)) = all_clips[i + 1]
                if nid_a in node_id_to_entry_id and nid_b in node_id_to_entry_id:
                    src_id = node_id_to_entry_id[nid_a]
                    dst_id = node_id_to_entry_id[nid_b]
                    k1 = (src_id, dst_id, "temporal_next")
                    k_after = (src_id, dst_id, "after")
                    if k1 not in used:
                        edges.append(Edge(src_id=src_id, dst_id=dst_id, rel_type="temporal_next", weight=1.0))
                        used.add(k1)
                        temporal_edge_count += 1
                    if k_after not in used:
                        edges.append(Edge(src_id=src_id, dst_id=dst_id, rel_type="after", weight=0.5))
                        used.add(k_after)
    return edges, temporal_edge_count


def synthesize_events(
    *,
    segments: Sequence[Dict[str, Any]],
    evidences: Sequence[GraphEvidence],
    entities: Sequence[GraphEntity],
    places_by_segment: Dict[str, str] | None = None,
    min_importance: float = 0.05,
) -> Tuple[List[GEvent], List[GraphEdge]]:
    """Create lightweight Event nodes and semantic edges.

    - Event summary is built from textual evidences within the segment.
    - Generates SUMMARIZES, INVOLVES, and OCCURS_AT edges with light gating.
    """

    events: list[GEvent] = []
    edges: list[GraphEdge] = []
    evidence_by_segment: dict[str, list[GraphEvidence]] = {}
    ev_to_entity: dict[str, str] = {}

    for ev in evidences:
        if ev.segment_id is None:
            continue
        evidence_by_segment.setdefault(str(ev.segment_id), []).append(ev)
    for ent in entities:
        for evid in ent.evidence_ids:
            ev_to_entity[str(evid)] = ent.id

    for idx, seg in enumerate(segments):
        seg_id = str(seg.get("segment_id") or seg.get("id") or f"seg_{idx}")
        seg_evs = evidence_by_segment.get(seg_id, [])
        texts = [ev.text for ev in seg_evs if ev.text]
        if not texts:
            continue
        summary = "; ".join(dict.fromkeys(texts))[:512]
        importance = max(min_importance, min(1.0, 0.1 * len(texts)))
        event_id = f"event_{seg_id}"
        events.append(
            GEvent(
                id=event_id,
                summary=summary,
                time_origin="media",
                importance=importance,
                t_abs_start=None,
                t_abs_end=None,
            )
        )
        edges.append(GraphEdge(src_id=event_id, dst_id=seg_id, rel_type="SUMMARIZES", weight=1.0))
        attached_entities = {ev_to_entity[e.id] for e in seg_evs if ev_to_entity.get(e.id)}
        for ent_id in attached_entities:
            edges.append(GraphEdge(src_id=event_id, dst_id=ent_id, rel_type="INVOLVES", weight=importance))
        if places_by_segment:
            place_id = places_by_segment.get(seg_id)
            if place_id:
                edges.append(GraphEdge(src_id=event_id, dst_id=place_id, rel_type="OCCURS_AT", weight=importance))

    return events, edges


def link_events(events: Sequence[GEvent]) -> List[GraphEdge]:
    """Create NEXT_EVENT edges sorted by creation order."""

    edges: list[GraphEdge] = []
    if len(events) < 2:
        return edges

    ordered = list(events)
    for i in range(len(ordered) - 1):
        a = ordered[i]
        b = ordered[i + 1]
        edges.append(GraphEdge(src_id=a.id, dst_id=b.id, rel_type="NEXT_EVENT", weight=1.0))
    return edges


__all__ = ["build_temporal_edges", "synthesize_events", "link_events"]
