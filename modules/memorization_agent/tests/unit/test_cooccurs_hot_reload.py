from __future__ import annotations

from modules.memorization_agent.application.runtime_config import set_cooccurs_override, reset_cooccurs_defaults
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.contracts.memory_models import Edge


class _Node:
    def __init__(self, t, contents, ts, clip):
        self.type = t
        self.metadata = {"contents": contents, "timestamp": ts, "clip_id": clip}


class _VG:
    def __init__(self):
        self.nodes = {
            1: _Node("episodic", ["A <face_1>"], 0.0, "c1"),
            2: _Node("episodic", ["B <face_1>"], 1.0, "c1"),
            3: _Node("episodic", ["C <face_2>"], 8.0, "c1"),
        }
        self.edges = []


def test_hot_reload_cooccurs_params():
    vg = _VG()
    mapper = VideoGraphMapper()

    # default: window=3s, overlap_only=false, max_pairs=20 → expect edges between (1,2) and (1,3?) (time window filters out 1-3)
    entries, edges = mapper.map(vg, defaults={})
    co = [e for e in edges if isinstance(e, Edge) and e.rel_type == "co_occurs"]
    assert len(co) == 1

    # enable entity_overlap_only and shrink window to 1s → still (1,2) because overlap face_1 and within 1s? 0→1 diff=1 ok
    set_cooccurs_override(time_window_s=1.0, entity_overlap_only=True, max_pairs_per_clip=5)
    entries2, edges2 = mapper.map(vg, defaults={})
    co2 = [e for e in edges2 if isinstance(e, Edge) and e.rel_type == "co_occurs"]
    assert len(co2) == 1

    # set window to 0.5s → (1,2) filtered out
    set_cooccurs_override(time_window_s=0.5)
    entries3, edges3 = mapper.map(vg, defaults={})
    co3 = [e for e in edges3 if isinstance(e, Edge) and e.rel_type == "co_occurs"]
    assert len(co3) == 0
    # reset to defaults to avoid impacting other tests
    reset_cooccurs_defaults()
