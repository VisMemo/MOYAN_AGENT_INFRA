from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List

import pytest

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memorization_agent.ops.videograph import VideoGraph
from modules.memory.application.service import MemoryService
from modules.memory.contracts.memory_models import MemoryEntry
from modules.memory.infra.audit_store import AuditStore
from modules.memory.infra.inmem_graph_store import InMemGraphStore
from modules.memory.infra.inmem_vector_store import InMemVectorStore


def _build_videograph() -> VideoGraph:
    vg = VideoGraph()
    e1 = vg.add_episodic_node({"contents": ["开场介绍"], "timestamp": 0.0, "clip_id": 0})
    e2 = vg.add_episodic_node({"contents": ["技术讲解"], "timestamp": 5.0, "clip_id": 0})
    img = vg.add_img_node({"contents": ["img://jian_frame0"], "embeddings": []})
    voice = vg.add_voice_node({"contents": ["讲者说话"], "embeddings": []})
    vg.add_edge(e1, img)
    vg.add_edge(e1, voice)
    vg.add_edge(e1, e2)
    return vg


def _defaults() -> Dict[str, Any]:
    return {"user_id": ["demo-user"], "memory_domain": "demo-domain", "run_id": "run-demo-jian"}


@pytest.mark.integration
def test_demo_video_pipeline_smoke(tmp_path: Path):
    video_path = Path("demo/data/Jian.mp4")
    if not video_path.exists():
        pytest.skip("demo/data/Jian.mp4 not present; skip demo pipeline smoke test")

    vec = InMemVectorStore({})
    gra = InMemGraphStore({})
    aud = AuditStore()
    svc = MemoryService(vec, gra, aud)
    mapper = VideoGraphMapper()

    cfg = OrchestratorConfig(concurrency=1, max_retries=1, summary_enabled=True, summary_sample=1.0)
    orch = Orchestrator(cfg)

    def step_probe(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"video_path": ctx["video_path"], "duration": 10.0}

    def step_slice(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"slices": [{"clip_id": 0, "t0": 0.0, "t1": 10.0}]}

    def step_vision(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"videograph": _build_videograph()}

    def step_audio(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"audio_ok": True}

    def step_fusion(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"videograph": ctx["results"]["vision"]["videograph"]}

    def step_build_graph(ctx: Dict[str, Any]) -> Dict[str, Any]:
        vg = ctx["results"]["fusion"]["videograph"]
        entries, edges = mapper.map(vg, defaults=_defaults())
        return {"entries": entries, "edges": edges}

    async def step_write_memory(ctx: Dict[str, Any]) -> Dict[str, Any]:
        payload = ctx["results"]["build_graph"]
        entries: List[MemoryEntry] = payload["entries"]
        edges = payload["edges"]
        await svc.write(entries, edges)
        return {"written": len(entries), "edges": len(edges)}

    def step_report(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"summary": {"ok": True, "video": ctx["video_path"], "written": ctx["results"]["write_memory"]["written"]}}

    orch.define_dag(
        [
            ("probe", step_probe, []),
            ("slice", step_slice, ["probe"]),
            ("vision", step_vision, ["slice"]),
            ("audio", step_audio, ["slice"]),
            ("fusion", step_fusion, ["vision", "audio"]),
            ("build_graph", step_build_graph, ["fusion"]),
            ("write_memory", step_write_memory, ["build_graph"]),
            ("report", step_report, ["write_memory"]),
        ]
    )

    res = asyncio.run(orch._run_dag(str(video_path), routing_ctx=_defaults()))
    assert res["ok"] is True
    # report summary stored在 results 中
    report = res["results"]["report"]["summary"]
    assert report["ok"] is True
    assert report["video"] == str(video_path)
    assert res["results"]["write_memory"]["written"] >= 3
    stored = vec.dump()
    assert stored
    for e in stored.values():
        assert e.metadata.get("memory_domain") == "demo-domain"
        assert "demo-user" in (e.metadata.get("user_id") or [])
