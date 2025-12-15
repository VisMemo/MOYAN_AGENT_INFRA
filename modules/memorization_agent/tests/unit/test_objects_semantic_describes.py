from __future__ import annotations

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.application.operators import register_operator, clear_operators
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


def _fake_objects_operator(ctx):
    # one detection "sofa" on frame 1
    return {"detections": [{"label": "sofa", "score": 0.95, "frame_id": 1}]}


def test_objects_semantic_nodes_and_describes_edges():
    clear_operators()
    register_operator("objects", _fake_objects_operator)

    # minimal ctx with one segment [0,10] covering frames [0..3]
    ctx = {
        "video_path": "/tmp/x.mp4",
        "routing_ctx": {},
        "slice": {
            "frames": ["f0", "f1", "f2", "f3"],
            "segments": [
                {"index": 0, "start": 0.0, "end": 10.0, "frame_start": 0, "frame_end": 3, "frame_count": 4}
            ],
        },
    }
    steps.step_vision(ctx)
    steps.step_fusion(ctx)

    vg = ctx.get("vg")
    entries, edges = VideoGraphMapper().map(vg, defaults={"user_id": ["u"], "memory_domain": "test", "run_id": "r"})

    # ensure a semantic text entry with contents == "sofa" exists
    labels = [e.contents[0] for e in entries if e.modality == "text" and e.kind == "semantic" and e.contents]
    # Production normalizes labels (e.g. "sofa" -> "couch") for stable recall.
    assert ("sofa" in labels) or ("couch" in labels)

    # ensure at least one describes edge exists
    rels = [e.rel_type for e in edges]
    assert "describes" in rels

    clear_operators()
