from __future__ import annotations

import asyncio
from typing import Any, Dict, List

from modules.memorization_agent.application import pipeline_steps as steps


class DummyAdapter:
    def __init__(self):
        self.updates: List[Dict[str, Any]] = []

    async def write(self, entries: List[Any], edges: List[Any]) -> Dict[str, Any]:
        return {"version": "batch-test", "count": len(entries)}

    async def update(self, memory_id: str, patch: Dict[str, Any], *, reason: str | None = None, confirm: bool | None = None) -> Dict[str, Any]:
        v = f"v-UPDATE-{memory_id}"
        self.updates.append({"id": memory_id, "patch": patch, "version": v})
        return {"ok": True, "version": v}

    async def link(self, *args, **kwargs):
        return {"ok": False}


def test_step_write_memory_records_applied_versions(monkeypatch):
    # Construct a minimal VG mapper state by stubbing map()
    class DummyMapper:
        @staticmethod
        def map(vg, defaults=None):
            # produce one entry with id 'new1'
            from modules.memory.contracts.memory_models import MemoryEntry
            e = MemoryEntry(id="new1", kind="semantic", modality="text", contents=["hello"], metadata=defaults or {})
            return [e], []

        @staticmethod
        def merge_in_batch(entries, edges):
            return entries, edges

        @staticmethod
        def merge_with_existing(entries, edges, index):
            # Simulate folding new entry to target 'old1'
            from modules.memory.contracts.memory_models import MemoryEntry
            folded = [MemoryEntry(id="old1", kind=entries[0].kind, modality=entries[0].modality, contents=entries[0].contents, metadata=entries[0].metadata)]
            return folded, edges, {"new1": "old1"}

        _dedup_key = staticmethod(lambda e: (e.kind, e.modality, tuple(e.contents)))

    monkeypatch.setattr(steps, "VideoGraphMapper", DummyMapper)

    from modules.memory.contracts.memory_models import MemoryEntry
    existing = MemoryEntry(id="old1", kind="semantic", modality="text", contents=["hello"], metadata={"user_id": ["u"], "memory_domain": "work", "run_id": "r0"})
    ctx: Dict[str, Any] = {
        "video_path": "/tmp/a.mp4",
        "vg": object(),
        "routing_ctx": {"user_id": ["u"], "memory_domain": "work", "run_id": "r1", "merge_policy": {"auto_apply_update": True}},
        "existing_entries": [existing],
        "memory_adapter": DummyAdapter(),
    }

    ok, out = asyncio.run(steps.step_write_memory(ctx))
    assert ok is True
    assert isinstance(out.get("applied_versions"), list)
    assert len(out["applied_versions"]) >= 1
    # suggestion items should carry version too
    sugg = out.get("merge_suggestions") or []
    assert any(isinstance(s.get("version"), str) for s in sugg if s.get("applied"))
