from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.contracts.memory_models import MemoryEntry, Edge


def make_text(text: str, *, source: str, domain: str = "work", run: str = "r1", user_id=None):
    md = {"memory_domain": domain, "run_id": run, "user_id": user_id or ["u1"], "source": source}
    return MemoryEntry(kind="semantic", modality="text", contents=[text], metadata=md)


def test_merge_in_batch_respects_source_for_same_text():
    a = make_text("hello world", source="objects")
    b = make_text("hello world", source="asr")
    c = make_text("hello world", source="llm_semantic")
    entries, edges = VideoGraphMapper.merge_in_batch([a, b, c], [])
    # all three should be kept due to different source
    assert len(entries) == 3
    sources = sorted([(e.metadata or {}).get("source") for e in entries])
    assert sources == ["asr", "llm_semantic", "objects"]

