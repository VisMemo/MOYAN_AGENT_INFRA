from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.contracts.memory_models import MemoryEntry, Edge


def make_text(kind: str, text: str, domain: str = "work", run: str = "r1", user_id=None):
    md = {"memory_domain": domain, "run_id": run, "user_id": user_id or ["u1"]}
    return MemoryEntry(kind=kind, modality="text", contents=[text], metadata=md)


def test_merge_with_existing_folds_ids_and_rewrites_edges():
    # existing index declares that a semantic "Alice likes pizza" already exists with id old-1
    existing_index = {}
    probe = make_text("semantic", "Alice likes pizza")
    key = VideoGraphMapper._dedup_key(probe)
    existing_index[key] = "old-1"

    # new batch contains duplicate + a fresh episodic, with an edge between them
    s_new = make_text("semantic", "Alice likes pizza")
    s_new.id = "new-sem-1"
    e_new = make_text("episodic", "Alice enters room")
    e_new.id = "new-epi-1"
    edges = [Edge(src_id=s_new.id, dst_id=e_new.id, rel_type="describes")]

    kept, new_edges, id_fold = VideoGraphMapper.merge_with_existing([s_new, e_new], edges, existing_index)

    # semantic is folded into old-1; episodic kept
    assert all(ent.id != "new-sem-1" for ent in kept)
    assert any(ent.id == "new-epi-1" for ent in kept)
    # edge rewritten to point from old-1
    assert any(ed.src_id == "old-1" and ed.rel_type == "describes" for ed in new_edges)
    # id map records the fold
    assert id_fold.get("new-sem-1") == "old-1"

