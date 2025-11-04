from __future__ import annotations

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.ops.videograph import VideoGraph


def test_step_fusion_populates_event_sequence_by_clip() -> None:
    ctx = {
        "routing_ctx": {},
        "slice": {
            "segments": [
                {"index": 5, "start": 0.0, "end": 2.0, "frame_start": 0, "frame_end": 1},
                {"index": 5, "start": 2.0, "end": 4.0, "frame_start": 2, "frame_end": 3},
                {"index": 7, "start": 4.0, "end": 6.0, "frame_start": 4, "frame_end": 5},
            ]
        },
        "vision": {},
        "audio": {},
    }
    ctx["vg"] = VideoGraph()

    steps.step_fusion(ctx)

    vg = ctx["vg"]
    seq_map = getattr(vg, "event_sequence_by_clip", {})
    assert 5 in seq_map and 7 in seq_map

    seq_clip5 = seq_map[5]
    assert len(seq_clip5) == 2
    ts = [float(getattr(vg.nodes.get(nid), "metadata", {}).get("timestamp", 0.0)) for nid in seq_clip5]
    assert ts == sorted(ts), "clip 5 episodic nodes should be ordered by timestamp"

    seq_clip7 = seq_map[7]
    assert len(seq_clip7) == 1
