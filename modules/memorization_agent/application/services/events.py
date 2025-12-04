from __future__ import annotations

from typing import Any, Dict, Iterable, List, Tuple

from modules.memory import Edge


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
                    if k1 not in used:
                        edges.append(Edge(src_id=src_id, dst_id=dst_id, rel_type="temporal_next", weight=1.0))
                        used.add(k1)
                        temporal_edge_count += 1
    return edges, temporal_edge_count


__all__ = ["build_temporal_edges"]
