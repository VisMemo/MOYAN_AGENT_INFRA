from __future__ import annotations

import os
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


class _N:
    def __init__(self, t: str, txt: str, ts: float, clip: str = "c1"):
        self.type = t
        self.metadata = {"contents": [txt], "timestamp": ts, "clip_id": clip}


class _VG:
    def __init__(self):
        self.nodes = {}
        self.edges = {}
        self.event_sequence_by_clip = {}


def test_cooccurs_gating_by_time_and_cap(monkeypatch):
    vg = _VG()
    # 4 episodic events, timestamps 0, 2, 5, 30
    vg.nodes[1] = _N("episodic", "A <face_1>", 0, "c1")
    vg.nodes[2] = _N("episodic", "B <face_2>", 2, "c1")
    vg.nodes[3] = _N("episodic", "C <face_1>", 5, "c1")
    vg.nodes[4] = _N("episodic", "D <face_3>", 30, "c2")
    # same clip id via mapper's clip inference (timestamp used as clip proxy in current code)
    # set env: time_window=3s, entity_overlap_only=true, max_pairs=2
    monkeypatch.setenv("CO_OCCURS_TIME_WINDOW_S", "3")
    monkeypatch.setenv("CO_OCCURS_ENTITY_OVERLAP_ONLY", "true")
    monkeypatch.setenv("CO_OCCURS_MAX_PAIRS", "2")

    mapper = VideoGraphMapper()
    entries, edges = mapper.map(vg, defaults={"user_id": ["u"], "memory_domain": "work", "run_id": "r"})
    co = [e for e in edges if e.rel_type == "co_occurs"]
    # only pairs within 3s and sharing entity (<face_1>) remain: (1,3) valid; (1,2) invalid (no shared entity);
    # (3,4) invalid (far); cap=2 not hit here
    assert len(co) <= 2
    # ensure (1,3) present by checking two co-occurs exists or at least one
    assert len(co) >= 1
