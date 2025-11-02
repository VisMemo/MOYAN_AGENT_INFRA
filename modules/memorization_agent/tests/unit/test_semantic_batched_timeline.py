from __future__ import annotations

import asyncio
from typing import Any, Dict, List

import pytest

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class FakeGeminiAdapter:
    """Fake google-genai-like adapter; returns per-batch timeline referencing img1..img3."""

    def __init__(self) -> None:
        self.kind = "google_genai"
        self.calls: List[Dict[str, Any]] = []

    def generate(self, messages: List[Dict[str, Any]], response_format=None) -> str:
        self.calls.append({"msg": messages, "rf": response_format})
        # Return fenced JSON to exercise enhanced parser
        return "```json\n{\n  \"events\": [ {\n    \"text\": \"人物在客厅交谈\", \"images\": [\"img1\", \"img3\"]\n  } ]\n}\n```"


@pytest.mark.asyncio
async def test_batched_timeline_maps_to_semantic_objects():
    # ctx with frames and segments (4 frames to trigger batching since images_per_batch=3)
    ctx: Dict[str, Any] = {
        "routing_ctx": {
            "enable_llm_semantic": True,
            "llm_semantic": {
                "prompt_profile": "rich_context",
                "batch": {"mode": "multi", "batches": 1, "images_per_batch": 3},
            },
        },
        "slice": {
            "frames": ["f0", "f1", "f2", "f3"],
            "sample_fps": 1.0,
            "segments": [
                {"index": 0, "frame_start": 0, "frame_end": 3, "start": 0.0, "end": 4.0}
            ],
        },
    }
    # Inject provider with fake adapter
    prov = M3StyleLLMProvider(adapter=FakeGeminiAdapter())
    ctx["llm_provider"] = prov

    # run semantic enhance
    steps.step_semantic_enhance(ctx)

    # step_write_memory should consume semantic_objects
    # inject dummy memory adapter to capture entries
    class DummyMemoryAdapter:
        async def write(self, entries, edges):
            self.entries = list(entries)
            return {"version": "v", "count": len(entries)}
        async def link(self, *a, **k):
            return {"ok": True}
        async def update(self, *a, **k):
            return {"ok": True}

    ctx["memory_adapter"] = DummyMemoryAdapter()
    ok, res = await steps.step_write_memory(ctx)
    assert ok is True
    # verify semantic_objects exists and has time mapping
    objs = ctx.get("semantic_objects")
    assert isinstance(objs, list) and len(objs) >= 1
    o0 = objs[0]
    assert ("timestamp" in o0) or ("start" in o0)
    assert o0.get("time_source") == "llm_inferred"
