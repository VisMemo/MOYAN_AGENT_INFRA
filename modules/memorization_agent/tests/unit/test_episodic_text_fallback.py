from __future__ import annotations

from modules.memorization_agent.application.pipeline_steps import _ensure_episodic_text_fallback
from modules.memorization_agent.ops.videograph import VideoGraph


def test_episodic_text_fallback_fills_empty_contents():
    vg = VideoGraph()
    # Create one episodic node without contents (fusion deliberately does this)
    epi = vg.add_episodic_node({"clip_id": 0, "start": 1.0, "end": 2.0, "segment_label": "segment#0 [1.00-2.00]"})
    # Link to a face/img node so fallback can include it
    face = vg.add_img_node({"embeddings": [], "contents": ["frame://x"]})
    vg.add_edge(epi, face)

    filled = _ensure_episodic_text_fallback(vg)
    assert filled >= 1

    md = vg.nodes[epi].metadata
    assert isinstance(md.get("contents"), list)
    assert md["contents"] and "event" in md["contents"][0]
    assert "clip=0" in md["contents"][0]
    assert "face_" in md["contents"][0]

