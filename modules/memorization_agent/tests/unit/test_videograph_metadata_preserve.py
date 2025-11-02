from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memorization_agent.ops import videograph as vg_mod


def test_mapper_preserves_node_metadata_source_and_times():
    vg = vg_mod.VideoGraph()
    # add a semantic node with rich metadata
    nid = vg.add_semantic_node({
        "contents": ["kitchen"],
        "clip_id": 3,
        "timestamp": 12.5,
        "start": 12.3,
        "end": 12.8,
        "source": "scene",
        "score": 0.91,
    })
    mapper = VideoGraphMapper()
    entries, edges = mapper.map(vg, defaults={"user_id": ["u"], "memory_domain": "demo", "run_id": "r"})
    assert len(entries) >= 1
    # find the entry for this node: semantic+text+contents[0]=="kitchen"
    got = None
    for e in entries:
        if e.kind == "semantic" and e.modality == "text" and e.contents and e.contents[0] == "kitchen":
            got = e
            break
    assert got is not None
    md = got.metadata or {}
    assert md.get("source") == "scene"
    assert md.get("clip_id") == 3
    assert md.get("timestamp") == 12.5
    assert md.get("start") == 12.3
    assert md.get("end") == 12.8

