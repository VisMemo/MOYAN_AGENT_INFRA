from __future__ import annotations

import asyncio
from typing import Any, Dict, List

import pytest

from modules.memorization_agent.application import pipeline_steps as steps


class _VG:
    def __init__(self):
        # minimal VG: one episodic node with no contents, clip 0 at [10,12]
        self.nodes: Dict[int, Any] = {}

        class _N:
            pass

        e1 = _N()
        e1.type = "episodic"
        e1.metadata = {"timestamp": 10.0, "start": 10.0, "end": 12.0, "clip_id": 0, "contents": []}
        e1.embeddings = None
        self.nodes[1] = e1
        self.edges: Dict[tuple[int, int], float] = {}


class CaptureAdapter:
    def __init__(self):
        self.entries: List[Any] = []
        self.edges: List[Any] = []

    async def write(self, entries: List[Any], edges: List[Any]) -> Dict[str, Any]:
        self.entries = list(entries)
        self.edges = list(edges)
        return {"version": "v", "count": len(entries)}

    async def link(self, *args, **kwargs):
        return {"ok": True}

    async def update(self, *args, **kwargs):
        return {"version": "v2"}


@pytest.mark.asyncio
async def test_episodic_contents_filled_from_structured_semantic() -> None:
    ctx: Dict[str, Any] = {
        "vg": _VG(),
        "routing_ctx": {"user_id": ["u"], "memory_domain": "d", "run_id": "r", "enable_llm_semantic": True},
        "memory_adapter": CaptureAdapter(),
        # structured semantic with matching clip and overlapping time
        "semantic_objects": [
            {"text": "一个人坐在沙发上看电视。", "timestamp": 11.0, "clip_id": 0, "time_source": "llm_inferred"}
        ],
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True
    ad: CaptureAdapter = ctx["memory_adapter"]  # type: ignore

    # find episodic entries and assert contents not empty
    episodics = [e for e in ad.entries if getattr(e, "kind", "") == "episodic"]
    assert episodics, "expected episodic entries present"
    assert any((e.contents and isinstance(e.contents, list) and e.contents[0]) for e in episodics), "episodic contents should be filled from structured semantics"

