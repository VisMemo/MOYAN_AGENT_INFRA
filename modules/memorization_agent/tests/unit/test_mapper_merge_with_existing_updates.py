from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.contracts.memory_models import MemoryEntry, Edge


def make_text(kind: str, text: str, domain: str = "work", run: str = "r1", user_id=None, source: str | None = None, ts: float | None = None, clip: int | None = None):
    md = {"memory_domain": domain, "run_id": run, "user_id": user_id or ["u1"]}
    if source is not None:
        md["source"] = source
    if ts is not None:
        md["timestamp"] = ts
    if clip is not None:
        md["clip_id"] = clip
    return MemoryEntry(kind=kind, modality="text", contents=[text], metadata=md)


def test_merge_with_existing_collects_metadata_updates():
    # existing says "hello world" already exists with id old-1
    existing_index = {}
    probe = make_text("semantic", "hello world")
    key = VideoGraphMapper._dedup_key(probe)
    existing_index[key] = "old-1"

    # new batch has same text but provides source/timestamp/clip
    s_new = make_text("semantic", "hello world", source="asr", ts=1.23, clip=7)
    s_new.id = "new-sem-1"
    kept, new_edges, id_fold, patches = VideoGraphMapper.merge_with_existing_collect_updates([s_new], [], existing_index)
    # entry folded
    assert not kept
    # id map recorded
    assert id_fold.get("new-sem-1") == "old-1"
    # patches include safe metadata keys
    assert "old-1" in patches
    md = patches["old-1"].get("metadata")
    assert md.get("source") == "asr"
    assert md.get("timestamp") == 1.23
    assert md.get("clip_id") == 7

