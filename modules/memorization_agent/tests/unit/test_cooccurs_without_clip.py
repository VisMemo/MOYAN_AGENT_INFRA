from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.contracts.memory_models import Edge


class _N:
    def __init__(self, t: str, txt: str, ts: float):
        self.type = t
        self.metadata = {"contents": [txt], "timestamp": ts}


class _VG:
    def __init__(self):
        # No clip_id provided
        self.nodes = {
            1: _N("episodic", "A <face_1>", 1.0),
            2: _N("episodic", "B <face_1>", 2.5),
            3: _N("episodic", "C <face_2>", 10.0),
        }
        self.edges = []


def test_cooccurs_groups_nodes_without_clip():
    vg = _VG()
    mapper = VideoGraphMapper()
    entries, edges = mapper.map(vg, defaults={})
    co = [e for e in edges if isinstance(e, Edge) and e.rel_type == "co_occurs"]
    # within default 3s window, (1,2) should co-occur even without explicit clip
    assert len(co) >= 1
