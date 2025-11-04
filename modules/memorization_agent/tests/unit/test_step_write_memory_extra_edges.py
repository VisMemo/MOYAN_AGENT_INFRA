from __future__ import annotations

import asyncio
from typing import Any, Dict, List

import pytest

from modules.memorization_agent.application import pipeline_steps as steps


class _VG:
    def __init__(self):
        # minimal VG: two episodic nodes in clip 1 with timestamps
        self.nodes: Dict[int, Any] = {}

        class _N:
            pass

        e1 = _N(); e1.type = "episodic"; e1.metadata = {"contents": ["event A"], "timestamp": 10.0, "clip_id": 1}; e1.embeddings = None
        e2 = _N(); e2.type = "episodic"; e2.metadata = {"contents": ["event B"], "timestamp": 20.0, "clip_id": 1}; e2.embeddings = None
        self.nodes[1] = e1
        self.nodes[2] = e2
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
async def test_extra_edges_are_built_before_merge() -> None:
    ctx: Dict[str, Any] = {
        "vg": _VG(),
        "routing_ctx": {"user_id": ["u"], "memory_domain": "d", "run_id": "r", "enable_llm_semantic": True},
        "memory_adapter": CaptureAdapter(),
        # structured semantic with clip_id to trigger DESCRIBES
        "semantic_objects": [
            {"text": "summary text", "timestamp": 12.0, "clip_id": 1, "time_source": "llm_inferred"}
        ],
        # asr with timestamp also in clip 1
        "asr_memories": [
            {"text": "hello world", "timestamp": 11.0, "clip_id": 1}
        ],
        # thumbnails for clip 1
        "segment_thumbnails": {1: ["file:///tmp/thumb1.jpg"]},
        "segment_clip_image": {1: [0.01, 0.02]},
    }

    ok, _ = await steps.step_write_memory(ctx)
    assert ok is True
    ad: CaptureAdapter = ctx["memory_adapter"]  # type: ignore

    # Build id->entry map for inspection
    id2e = {e.id: e for e in ad.entries if getattr(e, "id", None)}

    # helper to locate edges by type
    def edges_of(rel: str) -> list:
        return [ed for ed in ad.edges if getattr(ed, "rel_type", "").lower() == rel.lower()]

    # Expect at least one DESCRIBES (llm/asr → episodic)
    desc = edges_of("describes")
    assert desc, "expected DESCRIBES edges for llm/asr extras"
    # Validate direction: src is llm_semantic/asr entry, dst is episodic
    ok_dirs = 0
    for ed in desc:
        src_e = id2e.get(ed.src_id)
        dst_e = id2e.get(ed.dst_id)
        if not src_e or not dst_e:
            continue
        src = (src_e.metadata or {}).get("source")
        if src in ("llm_semantic", "asr") and dst_e.kind == "episodic":
            ok_dirs += 1
    assert ok_dirs >= 1

    # Expect at least one APPEARS_IN (episodic → thumbnail image)
    app = edges_of("appears_in")
    assert app, "expected APPEARS_IN edges for thumbnails"
    ok_app = 0
    for ed in app:
        s = id2e.get(ed.src_id)
        d = id2e.get(ed.dst_id)
        if not s or not d:
            continue
        if s.kind == "episodic" and d.modality == "image" and (d.metadata or {}).get("source") == "thumbnail":
            ok_app += 1
    assert ok_app >= 1

