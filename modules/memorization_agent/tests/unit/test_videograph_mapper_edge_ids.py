from __future__ import annotations

from typing import Any

from modules.memorization_agent.ops.videograph import VideoGraph
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


def build_min_vg() -> Any:
    vg = VideoGraph()
    # one segment clip 0
    # semantic nodes (objects) in clip 0
    s1 = vg.add_semantic_node({"contents": ["couch"], "clip_id": 0, "timestamp": 0.1})
    s2 = vg.add_semantic_node({"contents": ["tv"], "clip_id": 0, "timestamp": 0.2})
    # episodic node for this clip
    e1 = vg.add_episodic_node({"contents": ["segment#0"], "clip_id": 0, "timestamp": 0.0})
    # link semantic -> episodic (step_fusion 行为之一）
    vg.add_edge(s1, e1)
    vg.add_edge(s2, e1)
    return vg


def test_mapper_assigns_stable_ids_and_maps_edges():
    vg = build_min_vg()
    mapper = VideoGraphMapper()
    entries, edges = mapper.map(vg, defaults={"user_id": ["u"], "memory_domain": "test", "run_id": "r"})

    # ids: for VG-backed entries we expect tmp-vg-<nid>
    # collect all ids, ensure they are non-empty and distinct per VG node
    ids = set()
    for e in entries:
        assert e.id, "entry.id must be assigned"
        ids.add(e.id)
    assert len(ids) == len(entries)

    # edges: should include describes edges (semantic->episodic) for both links
    rels = [ed.rel_type for ed in edges]
    assert "describes" in rels, "expected describes edges present"

    # ensure no self-loop caused by collapsed ids
    for ed in edges:
        assert ed.src_id != ed.dst_id, "edge must not collapse to self-loop"

