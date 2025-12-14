from __future__ import annotations

from typing import Dict, Iterable, List, Optional, Tuple

from modules.memory.contracts.graph_models import GraphEdge as GEdge
from modules.memory.contracts.graph_models import UtteranceEvidence as GUtterance


def build_event_supported_by_utterances(
    *,
    tenant_id: str,
    events: Iterable[Tuple[str, Optional[str]]],
    utterances: List[GUtterance],
) -> List[GEdge]:
    """Build Event -> UtteranceEvidence SUPPORTED_BY edges (v1.0).

    `events` is iterable of (event_id, segment_id).
    """

    seg_to_utts: Dict[str, List[str]] = {}
    for utt in utterances:
        sid = getattr(utt, "segment_id", None)
        if sid:
            seg_to_utts.setdefault(str(sid), []).append(str(utt.id))

    edges: List[GEdge] = []
    edge_keys: set[tuple[str, str, str]] = set()
    for event_id, segment_id in events:
        if not segment_id:
            continue
        for utt_id in seg_to_utts.get(str(segment_id), []):
            k = (str(event_id), str(utt_id), "SUPPORTED_BY")
            if k in edge_keys:
                continue
            edges.append(
                GEdge(
                    src_id=str(event_id),
                    dst_id=str(utt_id),
                    rel_type="SUPPORTED_BY",
                    tenant_id=tenant_id,
                    src_type="Event",
                    dst_type="UtteranceEvidence",
                    layer="fact",
                    role="asr",
                    weight=1.0,
                )
            )
            edge_keys.add(k)
    return edges


__all__ = ["build_event_supported_by_utterances"]

