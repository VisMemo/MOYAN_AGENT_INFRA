from __future__ import annotations

from demo.backend.services.nb02_runner import build_graph_snapshot, NB02Context


class _DummyNode:
    def __init__(self, nid: int, ntype: str, contents: str):
        self.type = ntype
        self.metadata = {"contents": [contents], "clip_id": 0, "timestamp": 0.0}
        self.degree = 1


class _DummyVG:
    def __init__(self):
        self.nodes = {1: _DummyNode(1, "person", "Alice"), 2: _DummyNode(2, "episodic", "segment#0")}
        self.edges = {(1, 2): 1.0}


def test_build_graph_snapshot_minimal():
    ctx = {"vg": _DummyVG(), "build_graph": {"vg_nodes": 2, "vg_edges": 1, "graph_density": 0.5}}
    snap = build_graph_snapshot(NB02Context(ctx=ctx))
    assert len(snap["nodes"]) == 2
    assert len(snap["edges"]) == 1
    assert snap["summary"]["vg_nodes"] == 2

