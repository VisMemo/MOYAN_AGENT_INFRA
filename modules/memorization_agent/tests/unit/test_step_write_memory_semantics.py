from __future__ import annotations

from typing import Any, Dict, List

import pytest

from modules.memorization_agent.application import pipeline_steps as steps


class DummyMemoryAdapter:
    def __init__(self) -> None:
        self.entries: List[Any] = []
        self.edges: List[Any] = []

    async def write(self, entries, edges):
        self.entries = list(entries)
        self.edges = list(edges)
        return {"version": "v-test", "count": len(entries)}

    async def link(self, *args, **kwargs):
        return {"ok": True}

    async def update(self, *args, **kwargs):
        return {"ok": True, "version": "v-upd"}


@pytest.mark.asyncio
async def test_step_write_memory_prefers_llm_semantics_over_fallback():
    from modules.memorization_agent.ops import videograph as vg_mod

    vg = vg_mod.VideoGraph()
    adapter = DummyMemoryAdapter()
    ctx: Dict[str, Any] = {
        "video_path": "/tmp/demo.mp4",
        "vg": vg,
        "slice": {"segments": []},
        "vision": {"semantic_nodes": []},
        "audio": {"id2audios": {}},
        "routing_ctx": {"user_id": ["u"], "memory_domain": "demo", "run_id": "r"},
        "semantic_memories": ["clip 0: contains living room."],
        "semantic_llm_debug": {
            "mode": "structured",
            "raw": {"facts": ["Speaker greets the meeting", "Team reviews agenda items"]},
        },
        "memory_adapter": adapter,
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True

    # ctx should now expose LLM facts (and preserve fallback separately)
    assert ctx.get("semantic_memories") == [
        "Speaker greets the meeting",
        "Team reviews agenda items",
    ]
    assert ctx.get("semantic_fallback_memories") == ["clip 0: contains living room."]

    llm_entries = [
        e for e in adapter.entries if getattr(e, "metadata", {}).get("source") == "llm_semantic"
    ]
    contents = [e.contents[0] for e in llm_entries if e.contents]
    assert contents == ["Speaker greets the meeting", "Team reviews agenda items"]

    assert all("living room" not in c for c in contents)
