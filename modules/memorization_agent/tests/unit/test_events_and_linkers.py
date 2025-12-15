from modules.memory import Edge, MemoryEntry

from modules.memorization_agent.application.services.events import build_temporal_edges
from modules.memorization_agent.application.services.semantic_linker import (
    build_executed_edges,
    build_located_in_edges,
)


class DummyVG:
    def __init__(self):
        self.event_sequence_by_clip = {0: [1, 2]}
        self.nodes = {
            1: type("N", (), {"metadata": {"timestamp": 0.0, "clip_id": 0, "device": "cam"}})(),
            2: type("N2", (), {"metadata": {"timestamp": 1.0, "clip_id": 0}})(),
        }


def test_build_temporal_edges_prefers_sequence():
    vg = DummyVG()
    node_id_to_entry_id = {1: "e1", 2: "e2"}
    node_id_to_clip = {1: 0, 2: 0}
    entries = [MemoryEntry(kind="episodic", modality="text", contents=["c1"], metadata={"timestamp": 0.0, "clip_id": 0})]
    edges, count = build_temporal_edges(videograph=vg, node_id_to_entry_id=node_id_to_entry_id, node_id_to_clip=node_id_to_clip, entries=entries)
    assert count == 1
    assert any(e.src_id == "e1" and e.dst_id == "e2" and e.rel_type == "temporal_next" for e in edges)


class DummyVGNoSequence:
    def __init__(self):
        self.event_sequence_by_clip = {}


def test_build_temporal_edges_emits_after_on_cross_clip_fallback():
    vg = DummyVGNoSequence()
    node_id_to_entry_id = {1: "e1", 2: "e2"}
    node_id_to_clip = {1: 0, 2: 1}
    entries = [
        MemoryEntry(id="e1", kind="episodic", modality="text", contents=["c1"], metadata={"timestamp": 0.0, "clip_id": 0}),
        MemoryEntry(id="e2", kind="episodic", modality="text", contents=["c2"], metadata={"timestamp": 0.0, "clip_id": 1}),
    ]

    edges, count = build_temporal_edges(
        videograph=vg,
        node_id_to_entry_id=node_id_to_entry_id,
        node_id_to_clip=node_id_to_clip,
        entries=entries,
    )

    assert count == 1
    assert any(e.rel_type == "temporal_next" for e in edges)
    assert any(e.rel_type == "after" for e in edges)


def test_semantic_linkers_emit_edges():
    vg = DummyVG()
    loc_edges = build_located_in_edges(
        nodes=[(1, vg.nodes[1])],
        location_to_entry_id={"room:lab": "loc1"},
        node_id_to_entry_id={1: "e1"},
    )
    assert not loc_edges  # no room metadata

    dev_edges = build_executed_edges(
        nodes=[(1, vg.nodes[1])],
        device_to_entry_id={"device:cam": "dev1"},
        node_id_to_entry_id={1: "e1"},
    )
    assert any(e.dst_id == "dev1" and e.rel_type == "executed" for e in dev_edges)
