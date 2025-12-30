from __future__ import annotations

import logging
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from modules.memory import Edge, GraphEvent as GEvent
from modules.memory.contracts.graph_models import GraphEdge
from modules.memorization_agent.domain.models import GraphEntity, GraphEvent, GraphEvidence

_logger = logging.getLogger(__name__)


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
                except (ValueError, TypeError) as e:
                    _logger.debug(
                        "memorization.events._clip_key.fallback_to_string",
                        extra={"clip_value": c, "error_type": type(e).__name__},
                    )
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


# =============================================================================
# Two-Layer Event Synthesis (L1: Detection, L2: Semantic)
# =============================================================================


def synthesize_detection_events(
    *,
    segments: Sequence[Dict[str, Any]],
    evidences: Sequence[GraphEvidence],
    entities: Sequence[GraphEntity],
    places_by_segment: Optional[Dict[str, str]] = None,
    min_importance: float = 0.05,
) -> Tuple[List[GraphEvent], List[GraphEdge]]:
    """L1: Synthesize events from Evidence aggregation (no LLM required).

    For each segment with evidence, creates an event summarizing detected items.
    Returns domain GraphEvent objects and relationship edges (SUMMARIZES, INVOLVES, OCCURS_AT).

    Args:
        segments: List of segment dicts with keys like segment_id, start, end
        evidences: Detection evidences (face, object, voice, ocr, etc.)
        entities: Clustered entities linked to evidences
        places_by_segment: Optional mapping from segment_id to place_id
        min_importance: Minimum importance score for events

    Returns:
        Tuple of (events, edges) where events are domain GraphEvent objects
    """
    events: list[GraphEvent] = []
    edges: list[GraphEdge] = []

    # Index evidences by segment
    evidence_by_segment: dict[str, list[GraphEvidence]] = {}
    for ev in evidences:
        seg_id = ev.segment_id
        if seg_id is None:
            continue
        evidence_by_segment.setdefault(str(seg_id), []).append(ev)

    # Index entity membership
    ev_to_entity: dict[str, str] = {}
    for ent in entities:
        for evid in ent.evidence_ids:
            ev_to_entity[str(evid)] = ent.id

    places_by_segment = places_by_segment or {}

    for idx, seg in enumerate(segments):
        seg_id = str(seg.get("segment_id") or seg.get("id") or f"seg_{idx}")
        seg_evs = evidence_by_segment.get(seg_id, [])

        if not seg_evs:
            continue

        # Build summary from detection types and texts
        summary_parts: list[str] = []
        modality_counts: dict[str, int] = {}
        texts: list[str] = []
        for ev in seg_evs:
            mod = ev.modality or "unknown"
            modality_counts[mod] = modality_counts.get(mod, 0) + 1
            if ev.text:
                texts.append(ev.text)

        # Generate summary from modality counts
        for mod, cnt in sorted(modality_counts.items(), key=lambda x: -x[1]):
            if mod == "face":
                summary_parts.append(f"{cnt} face(s) detected")
            elif mod == "object":
                summary_parts.append(f"{cnt} object(s)")
            elif mod == "voice":
                summary_parts.append(f"{cnt} voice segment(s)")
            elif mod == "ocr":
                summary_parts.append(f"{cnt} text region(s)")
            elif mod == "scene":
                summary_parts.append(f"scene: {cnt}")
            else:
                summary_parts.append(f"{mod}: {cnt}")

        # Add textual evidence (deduplicated, truncated)
        unique_texts = list(dict.fromkeys(texts))[:3]
        if unique_texts:
            summary_parts.append("; ".join(unique_texts))

        summary = " | ".join(summary_parts)[:512] if summary_parts else f"segment {seg_id}"

        # Calculate importance based on evidence count and confidence
        avg_conf = sum(ev.confidence for ev in seg_evs) / len(seg_evs) if seg_evs else 0.5
        importance = max(min_importance, min(1.0, 0.1 * len(seg_evs) * avg_conf))

        # Extract time range (use explicit None check to preserve valid 0.0)
        t_start = seg.get("start")
        if t_start is None:
            t_start = seg.get("t_media_start")
        t_end = seg.get("end")
        if t_end is None:
            t_end = seg.get("t_media_end")

        # Collect linked entities and evidence IDs
        evidence_ids = tuple(ev.id for ev in seg_evs)
        entity_ids = tuple(sorted({ev_to_entity[ev.id] for ev in seg_evs if ev.id in ev_to_entity}))

        # Get place if available
        place_id = places_by_segment.get(seg_id)

        event_id = f"event_{seg_id}"
        event = GraphEvent(
            id=event_id,
            summary=summary,
            segment_id=seg_id,
            t_media_start=float(t_start) if t_start is not None else None,
            t_media_end=float(t_end) if t_end is not None else None,
            evidence_ids=evidence_ids,
            entity_ids=entity_ids,
            place_id=place_id,
            importance=importance,
            source="detection",
        )
        events.append(event)

        # Build edges
        edges.append(GraphEdge(src_id=event_id, dst_id=seg_id, rel_type="SUMMARIZES", weight=1.0))

        for ent_id in entity_ids:
            edges.append(GraphEdge(src_id=event_id, dst_id=ent_id, rel_type="INVOLVES", weight=importance))

        if place_id:
            edges.append(GraphEdge(src_id=event_id, dst_id=place_id, rel_type="OCCURS_AT", weight=importance))

    return events, edges


def _extract_clip_id_from_segment(segment_id: Optional[str]) -> Optional[int]:
    """Extract clip index from segment_id pattern like 'source.mp4#0' or 'seg_0'."""
    if not segment_id:
        return None
    # Try pattern: source#N
    if "#" in segment_id:
        try:
            return int(segment_id.split("#")[-1])
        except (ValueError, IndexError):
            pass
    # Try pattern: seg_N or segment_N
    import re
    match = re.search(r"(?:seg|segment)_?(\d+)", segment_id, re.IGNORECASE)
    if match:
        return int(match.group(1))
    return None


def merge_semantic_events(
    detection_events: List[GraphEvent],
    semantic_objects: List[Dict[str, Any]],
    time_tolerance: float = 2.0,
) -> List[GraphEvent]:
    """L2: Enhance detection events with LLM-generated semantic descriptions.

    Matches semantic_objects to detection events by:
    1. Direct segment_id match
    2. Clip ID match (extracted from segment_id pattern)
    3. Time overlap or proximity

    Args:
        detection_events: L1 events from synthesize_detection_events()
        semantic_objects: LLM-generated descriptions with time info
        time_tolerance: Max time gap (seconds) for nearest-neighbor matching

    Returns:
        Updated list of events (some with LLM summaries, source="llm")
    """
    if not semantic_objects:
        return detection_events

    # Index semantic objects by clip_id / segment_id and track usage to avoid reuse
    sem_by_clip: dict[int, list[tuple[int, Dict[str, Any]]]] = {}
    sem_by_segment: dict[str, list[tuple[int, Dict[str, Any]]]] = {}
    for idx, obj in enumerate(semantic_objects):
        clip_id = obj.get("clip_id")
        if clip_id is not None:
            try:
                sem_by_clip.setdefault(int(clip_id), []).append((idx, obj))
            except (ValueError, TypeError):
                pass
        seg_id = obj.get("segment_id")
        if seg_id:
            sem_by_segment.setdefault(str(seg_id), []).append((idx, obj))

    result: list[GraphEvent] = []

    used_indices: set[int] = set()

    def _is_llm_source(obj: Dict[str, Any]) -> bool:
        """Check if object comes from LLM/VLM (not ASR)."""
        src = str(obj.get("source") or "").lower()
        return src not in ("asr", "speech", "transcript")

    def _find_best_candidate(
        candidates: list[tuple[int, Dict[str, Any]]]
    ) -> tuple[Optional[str], Optional[Dict[str, Any]], Optional[int]]:
        """Find best candidate, preferring LLM/VLM over ASR sources."""
        # First pass: look for non-ASR candidates
        for idx, obj in candidates:
            if idx in used_indices:
                continue
            if not _is_llm_source(obj):
                continue
            text = str(obj.get("text") or "").strip()
            if text:
                return text, obj, idx
        # Second pass: accept ASR if no VLM found
        for idx, obj in candidates:
            if idx in used_indices:
                continue
            text = str(obj.get("text") or "").strip()
            if text:
                return text, obj, idx
        return None, None, None

    for event in detection_events:
        best_text: Optional[str] = None
        best_obj: Optional[Dict[str, Any]] = None
        best_idx: Optional[int] = None

        # FIRST PRIORITY: Try VLM objects without time info (from string list fallback)
        # These should be used BEFORE any other matching (segment/clip/time)
        if best_text is None:
            for idx, obj in enumerate(semantic_objects):
                if idx in used_indices:
                    continue
                if not _is_llm_source(obj):
                    continue
                # Check if this is a VLM object without time info
                has_time_info = (
                    obj.get("start") is not None or
                    obj.get("end") is not None or
                    obj.get("timestamp") is not None or
                    obj.get("segment_id") is not None or
                    obj.get("clip_id") is not None
                )
                if has_time_info:
                    continue  # Skip objects with time info (they should match via segment/clip/time)
                text = str(obj.get("text") or "").strip()
                if text:
                    best_text = text
                    best_obj = obj
                    best_idx = idx
                    break  # Use first available VLM object

        # Second: Try segment match (if VLM priority didn't find anything)
        if best_text is None and event.segment_id and event.segment_id in sem_by_segment:
            candidates = sem_by_segment[event.segment_id]
            best_text, best_obj, best_idx = _find_best_candidate(candidates)

        # Third: Try clip_id match
        if best_text is None and event.segment_id:
            clip_id = _extract_clip_id_from_segment(event.segment_id)
            if clip_id is not None and clip_id in sem_by_clip:
                candidates = sem_by_clip[clip_id]
                best_text, best_obj, best_idx = _find_best_candidate(candidates)

        # Fourth: match by time overlap (will use ASR if no VLM matched above)
        if best_text is None and event.t_media_start is not None:
            ev_start = event.t_media_start
            ev_end = event.t_media_end or ev_start

            # Collect all candidates with their scores
            time_candidates: list[tuple[float, int, Dict[str, Any]]] = []
            for idx, obj in enumerate(semantic_objects):
                if idx in used_indices:
                    continue
                # Use explicit None check to preserve valid 0.0 start times
                obj_start = obj.get("start")
                if obj_start is None:
                    obj_start = obj.get("timestamp")
                if obj_start is None:
                    continue
                obj_end = obj.get("end")
                if obj_end is None:
                    obj_end = obj_start
                try:
                    os = float(obj_start)
                    oe = float(obj_end) if obj_end is not None else os
                except (ValueError, TypeError):
                    continue

                # Calculate overlap
                overlap_start = max(ev_start, os)
                overlap_end = min(ev_end, oe)
                overlap = max(0.0, overlap_end - overlap_start)

                # Also consider proximity for non-overlapping
                if overlap == 0:
                    gap = min(abs(ev_start - oe), abs(os - ev_end))
                    if gap > time_tolerance:
                        continue
                    score = 1.0 / (1.0 + gap)
                else:
                    score = overlap

                text = str(obj.get("text") or "").strip()
                if text and score > 0:
                    time_candidates.append((score, idx, obj))

            # Sort by: VLM first (is_llm=True sorts before False), then by score descending
            time_candidates.sort(key=lambda x: (not _is_llm_source(x[2]), -x[0]))
            if time_candidates:
                _, best_idx, best_obj = time_candidates[0]
                best_text = str(best_obj.get("text") or "").strip()

        if best_text:
            if best_idx is not None:
                used_indices.add(best_idx)
            event_type = None
            action = None
            actor_tag = None
            if best_obj:
                event_type = best_obj.get("event_type")
                action = best_obj.get("action")
                actor_tag = best_obj.get("actor_tag") or best_obj.get("actor_id")
                if event_type and str(event_type).lower() in ("null", "none", ""):
                    event_type = None
                if action and str(action).lower() in ("null", "none", ""):
                    action = None
                if actor_tag and str(actor_tag).lower() in ("null", "none", ""):
                    actor_tag = None
            result.append(event.with_semantic(best_text, event_type=event_type, action=action, actor_id=actor_tag))
        else:
            result.append(event)

    return result


def to_contract_events(events: Sequence[GraphEvent]) -> List[GEvent]:
    """Convert domain GraphEvent to Memory contract Event."""
    result: list[GEvent] = []
    for ev in events:
        result.append(
            GEvent(
                id=ev.id,
                summary=ev.summary,
                time_origin="media",
                importance=ev.importance,
                t_abs_start=None,  # Media time, not absolute
                t_abs_end=None,
                source=ev.source,
                # P0-2: Propagate VLM structured output fields
                event_type=getattr(ev, "event_type", None),
                action=getattr(ev, "action", None),
                actor_id=getattr(ev, "actor_id", None),
            )
        )
    return result


# =============================================================================
# Legacy API (backward compatibility)
# =============================================================================


def synthesize_events(
    *,
    segments: Sequence[Dict[str, Any]],
    evidences: Sequence[GraphEvidence],
    entities: Sequence[GraphEntity],
    places_by_segment: Dict[str, str] | None = None,
    min_importance: float = 0.05,
) -> Tuple[List[GEvent], List[GraphEdge]]:
    """Create lightweight Event nodes and semantic edges.

    DEPRECATED: Use synthesize_detection_events() + to_contract_events() instead.

    - Event summary is built from textual evidences within the segment.
    - Generates SUMMARIZES, INVOLVES, and OCCURS_AT edges with light gating.
    """
    domain_events, edges = synthesize_detection_events(
        segments=segments,
        evidences=evidences,
        entities=entities,
        places_by_segment=places_by_segment,
        min_importance=min_importance,
    )
    contract_events = to_contract_events(domain_events)
    return contract_events, edges


def link_events(events: Sequence[GraphEvent] | Sequence[GEvent]) -> List[GraphEdge]:
    """Create NEXT_EVENT edges sorted by creation order.

    Works with both domain GraphEvent and contract GEvent objects.
    """
    edges: list[GraphEdge] = []
    if len(events) < 2:
        return edges

    ordered = list(events)
    for i in range(len(ordered) - 1):
        a = ordered[i]
        b = ordered[i + 1]
        edges.append(GraphEdge(src_id=a.id, dst_id=b.id, rel_type="NEXT_EVENT", weight=1.0))
    return edges


__all__ = [
    "build_temporal_edges",
    "synthesize_detection_events",
    "merge_semantic_events",
    "to_contract_events",
    "synthesize_events",
    "link_events",
]
