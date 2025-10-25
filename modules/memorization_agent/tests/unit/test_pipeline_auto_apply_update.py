from __future__ import annotations

import asyncio
from typing import Any, Dict

from modules.memorization_agent.application.pipeline_steps import step_write_memory
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.contracts.memory_models import MemoryEntry, Edge


class VGOne:
    class N:
        def __init__(self, nid: int, t: str, text: str):
            self.type = t
            self.metadata = {"contents": [text]}

    def __init__(self):
        self.nodes = {1: VGOne.N(1, "semantic", "Alice likes pizza")}
        self.edges = {}
        self.event_sequence_by_clip = {}


class FakeAdapter:
    def __init__(self):
        self.written_entries = None
        self.written_edges = None
        self.updates: list[Dict[str, Any]] = []

    async def write(self, entries, edges):
        self.written_entries = [e.model_dump() for e in entries]
        self.written_edges = [ed.model_dump() for ed in edges]
        return {"version": "v", "count": len(entries)}

    async def link(self, *args, **kwargs):
        return {"ok": True}

    async def update(self, memory_id: str, patch: Dict[str, Any], *, reason: str | None = None, confirm: bool | None = None):
        self.updates.append({"id": memory_id, "patch": patch, "reason": reason})
        return {"ok": True, "version": "v2"}


def test_auto_apply_update_folds_and_updates():
    vg = VGOne()
    # existing entry in store (semantic text)
    existing = MemoryEntry(kind="semantic", modality="text", contents=["Alice likes pizza"], metadata={"memory_domain": "work", "user_id": ["u1"]})
    existing.id = "old-1"

    ctx: Dict[str, Any] = {
        "vg": vg,
        "routing_ctx": {
            "user_id": ["u1"],
            "memory_domain": "work",
            "run_id": "r1",
            "memory_mode": "local",
            "merge_policy": {"auto_apply_update": True},
        },
        "existing_entries": [existing],
    }
    adapter = FakeAdapter()
    ctx["memory_adapter"] = adapter

    ok, res = asyncio.run(step_write_memory(ctx))
    assert ok is True
    # Because of auto-apply UPDATE, the new semantic entry should be folded → nothing to write
    assert adapter.written_entries == [] or len(adapter.written_entries) == 0
    # And an update should be issued against target id old-1 with new contents
    assert any(u["id"] == "old-1" and u["patch"].get("contents") == ["Alice likes pizza"] for u in adapter.updates)
