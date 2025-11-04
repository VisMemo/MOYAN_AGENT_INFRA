from __future__ import annotations

import asyncio
from typing import Any, Dict, List

import pytest

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memory import MemoryEntry, Edge


class _VG:
    def __init__(self):
        # minimal VG: two episodic nodes in same clip with timestamps
        self.nodes: Dict[int, Any] = {}

        class _N:
            pass

        e1 = _N(); e1.type = "episodic"; e1.metadata = {"timestamp": 1.0, "clip_id": 0, "contents": ["E1"]}; e1.embeddings = None
        e2 = _N(); e2.type = "episodic"; e2.metadata = {"timestamp": 2.0, "clip_id": 0, "contents": ["E2"]}; e2.embeddings = None
        self.nodes[1] = e1
        self.nodes[2] = e2
        self.edges: Dict[tuple[int, int], float] = {}


class CaptureAdapter:
    def __init__(self):
        self.entries: List[MemoryEntry] = []
        self.edges: List[Edge] = []

    async def write(self, entries: List[MemoryEntry], edges: List[Edge]) -> Dict[str, Any]:
        self.entries = list(entries)
        self.edges = list(edges or [])
        return {"version": "v", "count": len(entries)}

    async def link(self, *args, **kwargs):
        return {"ok": True}

    async def update(self, *args, **kwargs):
        return {"version": "v2"}


@pytest.mark.asyncio
async def test_occurs_at_built_for_episodic() -> None:
    ctx: Dict[str, Any] = {
        "vg": _VG(),
        "routing_ctx": {"user_id": ["u1"], "memory_domain": "d1", "run_id": "r1"},
        "memory_adapter": CaptureAdapter(),
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True

    ad: CaptureAdapter = ctx["memory_adapter"]  # type: ignore
    id2 = {e.id: e for e in ad.entries if getattr(e, "id", None)}

    # find time entries
    time_entries = [e for e in id2.values() if getattr(e, "modality", "") == "structured" and (e.metadata or {}).get("entity_type") == "time"]
    assert time_entries, "expected time entries created for episodic nodes"

    # find occurs_at edges
    occurs = [ed for ed in ad.edges if getattr(ed, "rel_type", "").lower() == "occurs_at"]
    assert occurs, "expected OCCURS_AT edges from episodic to time entries"

