from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


class _VGNode:
    def __init__(self, nid: int, t: str, contents=None, timestamp=None, room=None, scene=None):
        self.id = nid
        self.type = t
        self.embeddings = []
        self.metadata = {}
        if contents is not None:
            self.metadata["contents"] = list(contents)
        if timestamp is not None:
            self.metadata["timestamp"] = timestamp
        if room is not None:
            self.metadata["room"] = room
        if scene is not None:
            self.metadata["scene"] = scene


class _VG:
    def __init__(self):
        self.nodes = {}
        self.edges = {}
        self.event_sequence_by_clip = {}


def test_extended_relations_describes_located_cooccurs():
    vg = _VG()
    # Two episodic nodes in same clip (1), with room=kitchen
    vg.nodes[1] = _VGNode(1, "episodic", contents=["cook start"], timestamp=1, room="kitchen")
    vg.nodes[2] = _VGNode(2, "episodic", contents=["cook end"], timestamp=1, room="kitchen")
    # One semantic in same clip (1)
    vg.nodes[3] = _VGNode(3, "semantic", contents=["recipe details"], timestamp=1)
    # Another episodic in different clip (2)
    vg.nodes[4] = _VGNode(4, "episodic", contents=["cleanup"], timestamp=2)

    mapper = VideoGraphMapper()
    defaults = {"user_id": ["u"], "memory_domain": "home", "run_id": "r1"}
    entries, edges = mapper.map(vg, defaults=defaults)

    # should have location node (kitchen)
    loc_entries = [e for e in entries if e.modality == "structured" and (e.metadata.get("entity_type") in ("room", "scene"))]
    assert any((e.contents and e.contents[0] == "kitchen") for e in loc_entries)

    # collect rel types
    rels = [ed.rel_type for ed in edges]
    # describes: semantic(3) -> episodic(1,2)
    assert rels.count("describes") >= 2
    # located_in: episodic(1,2) -> kitchen
    assert rels.count("located_in") >= 2
    # co_occurs: episodic(1) <-> episodic(2)
    assert "co_occurs" in rels

