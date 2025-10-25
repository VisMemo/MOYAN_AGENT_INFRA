from __future__ import annotations

import asyncio
import json
from typing import Any, Dict, List, Optional

import pytest

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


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


class DummyMemoryAdapter:
    def __init__(self):
        self.entries: List[Any] = []
        self.edges: List[Any] = []
        self.links: List[Dict[str, Any]] = []

    async def write(self, entries: List[Any], edges: List[Any]) -> Dict[str, Any]:
        self.entries = list(entries)
        self.edges = list(edges)
        return {"version": "test", "count": len(entries)}

    async def link(self, src_id: str, dst_id: str, rel_type: str, *, weight: float | None = None, confirm: bool | None = None) -> Dict[str, Any]:
        self.links.append({"src": src_id, "dst": dst_id, "rel_type": rel_type, "confirm": confirm})
        # mimic edit-safety reject when confirm is not True
        return {"ok": bool(confirm)}

    async def update(self, memory_id: str, patch: Dict[str, Any], *, reason: str | None = None, confirm: bool | None = None) -> Dict[str, Any]:
        return {"ok": True}


@pytest.mark.integration
def test_e2e_multimodal_semantic_and_write():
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
    dummy_mem = DummyMemoryAdapter()
    dummy_llm = M3StyleLLMProvider(adapter=DummyAdapter())

    def probe(ctx):
        ctx["meta"] = {"fps": 30, "duration": 1.0}
        return ctx["meta"]

    def slice_fn(ctx):
        ctx["slice"] = {"video_b64": "BASE64_VIDEO", "frames": ["BASE64_A", "BASE64_B"], "audio_b64": None}
        return ctx["slice"]

    def vision(ctx):
        # minimal VG placeholder (no heavy imports)
        class _VG:
            def __init__(self):
                self.nodes = {}
                self.edges = []
        ctx["vg"] = _VG()
        ctx["vision"] = {}
        return ctx["vision"]

    def audio(ctx):
        ctx["audio"] = {}
        return {}

    def semantic_enhance(ctx):
        ctx["llm_provider"] = dummy_llm
        return steps.step_semantic_enhance(ctx)

    def fusion(ctx):
        return steps.step_fusion(ctx)

    def build_graph(ctx):
        return steps.step_build_graph(ctx)

    async def write_memory(ctx):
        # inject dummy memory adapter to avoid network
        ctx["memory_adapter"] = dummy_mem
        return await steps.step_write_memory(ctx)

    def report(ctx):
        return steps.step_report(ctx)

    orch.define_dag([
        ("probe", probe, []),
        ("slice", slice_fn, ["probe"]),
        ("vision", vision, ["slice"]),
        ("audio", audio, ["slice"]),
        ("semantic_enhance", semantic_enhance, ["vision", "audio"]),
        ("fusion", fusion, ["vision", "audio"]),
        ("build_graph", build_graph, ["fusion", "semantic_enhance"]),
        ("write_memory", write_memory, ["build_graph"]),
        ("report", report, ["write_memory"]),
    ])

    res = asyncio.run(orch.process_video("/tmp/dummy.mp4", routing_ctx=routing_ctx))
    assert res["ok"] is True
    # entries written should include at least the semantic memory from LLM
    assert len(dummy_mem.entries) >= 1
    # confirm media attachments passed to adapter in user message
    msgs = dummy_llm._adapter.last_messages  # type: ignore[attr-defined]
    user = [m for m in msgs if m.get("role") == "user"][0]
    media = user.get("media") or []
    assert len(media) == 2
    assert all(m.get("type") == "image" for m in media)

