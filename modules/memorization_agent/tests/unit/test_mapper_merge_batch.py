from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.contracts.memory_models import MemoryEntry, Edge


def make_text(kind: str, text: str, domain: str = "work", run: str = "r1", user_id=None):
    md = {"memory_domain": domain, "run_id": run, "user_id": user_id or ["u1"]}
    return MemoryEntry(kind=kind, modality="text", contents=[text], metadata=md)


def test_merge_in_batch_dedup_entries_and_edges():
    e1 = make_text("semantic", "Alice likes pizza")
    e2 = make_text("semantic", "alice likes pizza")  # same normalized content
    e3 = make_text("episodic", "Alice enters room")
    e4 = make_text("episodic", "Alice enters room")  # duplicate
    e5 = make_text("semantic", "Other fact", domain="home")  # different domain, keep

    # Pre-assign ids to simulate mapping stage
    for i, e in enumerate([e1, e2, e3, e4, e5]):
        e.id = f"id{i}"

    edges = [
        Edge(src_id=e1.id, dst_id=e3.id, rel_type="describes"),
        Edge(src_id=e2.id, dst_id=e4.id, rel_type="describes"),  # duplicate after id fold
        Edge(src_id=e3.id, dst_id=e5.id, rel_type="co_occurs"),
        Edge(src_id=e3.id, dst_id=e5.id, rel_type="co_occurs"),  # exact duplicate
    ]

    out_e, out_edges = VideoGraphMapper.merge_in_batch([e1, e2, e3, e4, e5], edges)

    # e1/e2 merged; e3/e4 merged; e5 kept
    assert len(out_e) == 3
    texts = sorted([e.contents[0] for e in out_e])
    assert texts == sorted(["Alice likes pizza", "Alice enters room", "Other fact"])

    # describes edge collapsed (id folding) and duplicate co_occurs removed
    uniq = {(ed.src_id, ed.dst_id, ed.rel_type) for ed in out_edges}
    assert len(uniq) == len(out_edges)
    assert len(out_edges) == 2

