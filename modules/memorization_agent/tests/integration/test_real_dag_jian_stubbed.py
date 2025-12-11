from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List

import pytest

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application import pipeline_steps as steps
from modules.memory.application.service import MemoryService
from modules.memory.infra.inmem_vector_store import InMemVectorStore
from modules.memory.infra.inmem_graph_store import InMemGraphStore
from modules.memory.infra.audit_store import AuditStore


@pytest.mark.integration
def test_real_dag_stubbed_jian_generates_relations(tmp_path: Path):
    video_path = Path("demo/data/Jian.mp4")
    if not video_path.exists():
        pytest.skip("demo/data/Jian.mp4 not present; skip real dag stubbed test")

    vec = InMemVectorStore({})
    gra = InMemGraphStore({})
    aud = AuditStore()
    svc = MemoryService(vec, gra, aud)

    cfg = OrchestratorConfig(
        concurrency=1,
        parallel_videos=1,
        max_retries=1,
        cache_dir=str(tmp_path / ".cache"),
        artifacts_dir=str(tmp_path / ".artifacts"),
        summary_enabled=False,
    )
    orch = Orchestrator(cfg)

    defaults = {"user_id": ["u1"], "memory_domain": "demo", "run_id": "run-jian"}

    # stub heavy steps: use existing ops but short-circuit to simple vg with scene/object/voice/face
    def step_probe(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"video_path": ctx["video_path"], "duration": 5.0}

    def step_slice(ctx: Dict[str, Any]) -> Dict[str, Any]:
        # single segment
        ctx["slice"] = {"segments": [{"index": 0, "start": 0.0, "end": 5.0, "frame_start": 0, "frame_end": 10, "frame_count": 10}]}
        return ctx["slice"]

    def step_vision_stub(ctx: Dict[str, Any]) -> Dict[str, Any]:
        from modules.memorization_agent.ops import videograph as vg_mod

        vg = ctx.get("vg") or vg_mod.VideoGraph()
        ctx["vg"] = vg
        # face, voice, scene, object
        face_id = vg.add_img_node({"contents": ["img://jian_face"], "embeddings": []})
        voice_id = vg.add_voice_node({"contents": ["讲者"], "embeddings": []})
        scene_id = vg.add_semantic_node({"contents": ["客厅"], "entity_type": "scene"})
        obj_id = vg.add_semantic_node({"contents": ["沙发"], "entity_type": "object"})
        # build episodic node per segment
        epi = vg.add_episodic_node({"contents": ["片段"], "timestamp": 0.0, "clip_id": 0})
        vg.add_edge(epi, face_id)
        vg.add_edge(epi, voice_id)
        vg.add_edge(epi, scene_id)
        vg.add_edge(epi, obj_id)
        # voice-face cooccurrence to populate character_mappings
        vf_counts = {voice_id: {face_id: 2}}
        ctx["vision"] = {"semantic_nodes": []}
        ctx["audio"] = {"id2audios": {voice_id: [{"matched_node": voice_id, "start_time": "00:00", "end_time": "00:03", "asr": "hi"}]}}
        ctx["voice_face_counts"] = vf_counts
        return {"vg": vg}

    def step_audio_stub(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"audio_ok": True}

    def step_fusion_passthrough(ctx: Dict[str, Any]) -> Dict[str, Any]:
        # fusion already baked into vg; keep stats for downstream
        vg = ctx["vg"]
        return {"vg": vg, "episodic_nodes": [nid for nid, n in vg.nodes.items() if getattr(n, "type", None) == "episodic"]}

    async def step_write_memory_stub(ctx: Dict[str, Any]) -> Dict[str, Any]:
        payload = ctx.get("results", {})
        entries = payload.get("entries") or []
        edges = payload.get("edges") or []
        await svc.write(entries, edges)
        return {"written": len(entries), "edges": len(edges)}

    def step_report(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"summary": {"ok": True, "written": ctx["results"]["write_memory"]["written"]}}

    orch.define_dag(
        [
            ("probe", step_probe, []),
            ("slice", step_slice, ["probe"]),
            ("vision", step_vision_stub, ["slice"]),
            ("audio", step_audio_stub, ["slice"]),
            ("fusion", step_fusion_passthrough, ["vision", "audio"]),
            ("build_graph", lambda c: steps.step_build_graph({**c, "_eager_map_for_tests": True}), ["fusion"]),
            ("write_memory", step_write_memory_stub, ["build_graph"]),
            ("report", step_report, ["write_memory"]),
        ]
    )

    res = asyncio.run(orch._run_dag(str(video_path), routing_ctx=defaults))
    assert res["ok"] is True
    edges = res["results"].get("edges") or []
    rels = {ed.rel_type for ed in edges}
    assert {"appears_in", "said_by", "located_in", "describes"}.intersection(rels)
    # guard: metadata should carry three keys
    stored = vec.dump()
    assert stored
    for e in stored.values():
        assert e.metadata.get("memory_domain") == "demo"
        assert "u1" in (e.metadata.get("user_id") or [])
        assert e.metadata.get("run_id") == "run-jian"
