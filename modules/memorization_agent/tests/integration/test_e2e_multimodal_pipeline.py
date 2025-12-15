from __future__ import annotations

import asyncio
import base64
import json
from typing import Any, Dict, List, Optional

import pytest

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import count_user_images, get_user_content_parts


class DummyAdapter:
    def __init__(self):
        self.last_messages: List[Dict[str, Any]] = []

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        self.last_messages = messages
        # Return structured JSON with one semantic + one episodic + one equivalence pair
        return json.dumps({
            "episodic": ["[event t=10] someone waves"],
            "semantic": ["this is a short fact"],
            "equivalence": [["face_1", "Alice"]],
        })


@pytest.mark.integration
def test_e2e_multimodal_semantic_and_write(inprocess_memory_adapter, tmp_path):
    cfg = OrchestratorConfig(concurrency=1, max_retries=1, backoff_base_ms=1, backoff_max_ms=2, summary_sample=1.0)
    orch = Orchestrator(cfg)

    # routing context: enable LLM semantic (m3_style), and local memory mode (adapter will be injected below)
    routing_ctx = {
        "enable_llm_semantic": True,
        "llm_provider_name": "m3_style",
        "user_id": ["subject_1"],
        "memory_domain": "work",
        "run_id": "session-001",
        "memory_mode": "local",
    }

    # Prepare dummy memory adapter and provider
    dummy_mem = inprocess_memory_adapter
    dummy_llm = M3StyleLLMProvider(adapter=DummyAdapter())

    def probe(ctx):
        ctx["meta"] = {"fps": 30, "duration": 1.0}
        return ctx["meta"]

    def slice_fn(ctx):
        b64_a = base64.b64encode(b"a" * 64).decode("ascii")
        b64_b = base64.b64encode(b"b" * 64).decode("ascii")
        frames = [f"data:image/jpeg;base64,{b64_a}", f"data:image/jpeg;base64,{b64_b}"]
        ctx["slice"] = {"video_b64": "", "frames": frames, "audio_b64": None, "segments": []}
        # Minimal VG so write step persists at least one entry (avoid empty-write false negatives).
        class _N:
            def __init__(self, t: str, contents: List[str]):
                self.type = t
                self.metadata = {"contents": contents}

        class _VG:
            def __init__(self):
                self.nodes = {1: _N("episodic", ["someone waves"])}

        ctx["vg"] = _VG()
        return ctx["slice"]

    def semantic_enhance(ctx):
        ctx["llm_provider"] = dummy_llm
        # Avoid coupling this test to Vision/Audio steps; semantic prompt only needs frames.
        ctx.setdefault("vision", {})
        ctx.setdefault("audio", {})
        return steps.step_semantic_enhance(ctx)

    async def write_memory(ctx):
        # inject dummy memory adapter to avoid network
        ctx["memory_adapter"] = dummy_mem
        return await steps.step_write_memory(ctx)

    def report(ctx):
        return steps.step_report(ctx)

    orch.define_dag([
        ("probe", probe, []),
        ("slice", slice_fn, ["probe"]),
        ("semantic_enhance", semantic_enhance, ["slice"]),
        ("write_memory", write_memory, ["semantic_enhance"]),
        ("report", report, ["write_memory"]),
    ])

    video_path = tmp_path / "dummy.mp4"
    video_path.write_text("data")
    res = asyncio.run(orch.process_video(str(video_path), routing_ctx=routing_ctx))
    assert res["ok"] is True
    # in-process MemoryService should have persisted at least one entry (governance + id normalization included)
    assert dummy_mem.vector_store.by_id, "expected entries persisted into in-process vector store"
    # confirm media attachments passed to adapter in user message
    msgs = dummy_llm._adapter.last_messages  # type: ignore[attr-defined]
    assert count_user_images(msgs) == 2
    parts = get_user_content_parts(msgs)
    urls = [p.get("image_url", {}).get("url") for p in parts if isinstance(p, dict) and p.get("type") == "image_url"]
    assert len(urls) == 2
    assert all(isinstance(u, str) and u.startswith("data:image/jpeg;base64,") for u in urls)
