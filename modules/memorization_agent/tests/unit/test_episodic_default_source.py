from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memorization_agent.ops import videograph as vg_mod


def test_episodic_without_source_gets_default_episodic():
    vg = vg_mod.VideoGraph()
    # add episodic without source
    nid = vg.add_episodic_node({
        "contents": ["person opens the door"],
        "timestamp": 0.5,
        "clip_id": 0,
    })
    mapper = VideoGraphMapper()
    entries, _ = mapper.map(vg, defaults={"user_id": ["u"], "memory_domain": "demo", "run_id": "r"})
    got = None
    for e in entries:
        if e.kind == "episodic" and e.modality == "text" and e.contents and e.contents[0] == "person opens the door":
            got = e
            break
    assert got is not None
    assert (got.metadata or {}).get("source") == "episodic"


def test_episodic_with_source_preserves_given_source():
    vg = vg_mod.VideoGraph()
    # add episodic with explicit source
    nid = vg.add_episodic_node({
        "contents": ["water starts boiling"],
        "timestamp": 3.0,
        "clip_id": 1,
        "source": "sensor_event",
    })
    mapper = VideoGraphMapper()
    entries, _ = mapper.map(vg, defaults={"user_id": ["u"], "memory_domain": "demo", "run_id": "r"})
    got = None
    for e in entries:
        if e.kind == "episodic" and e.modality == "text" and e.contents and e.contents[0] == "water starts boiling":
            got = e
            break
    assert got is not None
    assert (got.metadata or {}).get("source") == "sensor_event"

