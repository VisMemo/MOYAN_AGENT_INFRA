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


class _VGOverlap:
    def __init__(self):
        self.nodes = {
            1: _Node("episodic", ["A <face_1>"], 0.0, "c1"),
            2: _Node("episodic", ["B <face_2>"], 1.0, "c1"),
            3: _Node("episodic", ["C <face_1>"], 2.0, "c1"),
        }
        self.edges = []


def test_hot_reload_cooccurs_params():
    vg = _VG()
    mapper = VideoGraphMapper()
    reset_cooccurs_defaults()
    try:
        # 本测试的目标是验证“hot reload override 生效”，而不是赌默认配置值。
        set_cooccurs_override(time_window_s=3.0, entity_overlap_only=False, max_pairs_per_clip=20)
        _, edges = mapper.map(vg, defaults={})
        co = [e for e in edges if isinstance(e, Edge) and e.rel_type == "co_occurs"]
        assert len(co) == 1

        # enable entity_overlap_only and shrink window to 1s → still (1,2)
        set_cooccurs_override(time_window_s=1.0, entity_overlap_only=True, max_pairs_per_clip=5)
        _, edges2 = mapper.map(vg, defaults={})
        co2 = [e for e in edges2 if isinstance(e, Edge) and e.rel_type == "co_occurs"]
        assert len(co2) == 1

        # set window to 0.5s → (1,2) filtered out
        set_cooccurs_override(time_window_s=0.5)
        _, edges3 = mapper.map(vg, defaults={})
        co3 = [e for e in edges3 if isinstance(e, Edge) and e.rel_type == "co_occurs"]
        assert len(co3) == 0
    finally:
        # reset to defaults to avoid impacting other tests
        reset_cooccurs_defaults()


def test_cooccurs_entity_overlap_requires_same_tag():
    vg = _VGOverlap()
    mapper = VideoGraphMapper()
    reset_cooccurs_defaults()
    try:
        set_cooccurs_override(time_window_s=10.0, entity_overlap_only=True, max_pairs_per_clip=20)
        _, edges = mapper.map(vg, defaults={})
        co = [e for e in edges if isinstance(e, Edge) and e.rel_type == "co_occurs"]
        assert len(co) == 1
        assert co[0].src_id == "tmp-vg-1"
        assert co[0].dst_id == "tmp-vg-3"
    finally:
        reset_cooccurs_defaults()
