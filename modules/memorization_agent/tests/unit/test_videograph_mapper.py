from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


class _VGNode:
    def __init__(self, nid: int, t: str, contents=None, timestamp=None):
        self.id = nid
        self.type = t
        self.embeddings = []
        self.metadata = {}
        if contents is not None:
            self.metadata["contents"] = list(contents)
        if timestamp is not None:
            self.metadata["timestamp"] = timestamp


class _VG:
    def __init__(self):
        self.nodes = {}
        self.edges = {}
        self.event_sequence_by_clip = {}


def test_mapper_text_img_voice_temporal():
    vg = _VG()
    # Nodes
    vg.nodes[1] = _VGNode(1, "episodic", contents=["event one"], timestamp=1)
    vg.nodes[2] = _VGNode(2, "img", contents=["imgb64"])
    vg.nodes[3] = _VGNode(3, "voice", contents=["hello world"])
    vg.nodes[4] = _VGNode(4, "episodic", contents=["event two"], timestamp=2)
    # Edges: text->img, text->voice
    vg.edges[(1, 2)] = 1.0
    vg.edges[(1, 3)] = 1.0
    # Temporal sequence
    vg.event_sequence_by_clip[1] = [1, 4]

    mapper = VideoGraphMapper()
    defaults = {"user_id": ["alice"], "memory_domain": "work", "run_id": "r1"}
    entries, edges = mapper.map(vg, defaults=defaults)

    # We expect 4 entries (two episodic text + one img + one voice)
    kinds = sorted([e.kind for e in entries])
    modalities = sorted([e.modality for e in entries])
    assert kinds.count("episodic") == 2
    assert "image" in modalities and "audio" in modalities
    for e in entries:
        md = e.metadata
        assert md.get("memory_domain") == "work"
        assert md.get("run_id") == "r1"
        assert "alice" in (md.get("user_id") or [])

    # Edge types
    rels = sorted([ed.rel_type for ed in edges])
    assert "appears_in" in rels
    assert "said_by" in rels
    assert "temporal_next" in rels

