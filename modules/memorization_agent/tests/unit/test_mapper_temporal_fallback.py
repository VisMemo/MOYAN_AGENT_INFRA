from __future__ import annotations

"""Tests for VideoGraphMapper temporal_next fallback when event_sequence_by_clip is missing.

We construct a minimal VideoGraph-like object with episodic nodes across two clips.
Expect temporal_next edges only within the same clip, ordered by timestamp.
"""

from typing import Any, Dict

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


class _Node:
    def __init__(self, ntype: str, ts: float | None = None, clip: int | None = None) -> None:
        self.type = ntype
        self.metadata: Dict[str, Any] = {}
        if ts is not None:
            self.metadata["timestamp"] = ts
        if clip is not None:
            self.metadata["clip_id"] = clip
        self.embeddings = None


class _VG:
    def __init__(self) -> None:
        self.nodes: Dict[int, Any] = {}
        self.edges: Dict[tuple[int, int], float] = {}
        # no event_sequence_by_clip to trigger fallback


def test_temporal_fallback_builds_edges_within_clip() -> None:
    vg = _VG()
    # clip 1 episodic nodes at t=10,20,30
    vg.nodes[1] = _Node("episodic", ts=10.0, clip=1)
    vg.nodes[2] = _Node("episodic", ts=20.0, clip=1)
    vg.nodes[3] = _Node("episodic", ts=30.0, clip=1)
    # clip 2 episodic node at t=5 (should not link across clips)
    vg.nodes[4] = _Node("episodic", ts=5.0, clip=2)

    mapper = VideoGraphMapper()
    entries, edges = mapper.map(vg, defaults={"user_id": ["u"], "memory_domain": "d"})

    # helper to check existence of temporal edge between two vg node ids
    def has_temporal(a: int, b: int) -> bool:
        aid = f"tmp-vg-{a}"
        bid = f"tmp-vg-{b}"
        return any(e.src_id == aid and e.dst_id == bid and e.rel_type == "temporal_next" for e in edges)

    assert has_temporal(1, 2)
    assert has_temporal(2, 3)
    # no cross-clip temporal edge to node 4
    assert not has_temporal(3, 4)
    assert not has_temporal(4, 1)

