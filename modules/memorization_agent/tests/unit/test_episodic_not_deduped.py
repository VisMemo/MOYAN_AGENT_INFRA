from __future__ import annotations

from modules.memory.contracts.memory_models import MemoryEntry, Edge
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


def _ep(ts: float, clip: int) -> MemoryEntry:
    return MemoryEntry(kind="episodic", modality="text", contents=[], metadata={"timestamp": ts, "clip_id": clip})


def test_merge_in_batch_keeps_distinct_episodic_by_time_and_clip():
    a = _ep(1.0, 0)
    b = _ep(2.5, 0)
    c = _ep(1.0, 1)
    merged, edges = VideoGraphMapper.merge_in_batch([a, b, c], [])
    kinds = [e.kind for e in merged]
    assert kinds.count("episodic") == 3, "episodic with different (clip_id,timestamp) must not be deduped"

