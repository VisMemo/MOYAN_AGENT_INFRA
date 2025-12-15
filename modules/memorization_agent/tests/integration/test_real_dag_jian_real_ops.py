from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, List

import pytest

from modules.memorization_agent.application import operators
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.application.service import MemoryService
from modules.memory.infra.audit_store import AuditStore
from modules.memory.infra.inmem_graph_store import InMemGraphStore
from modules.memory.infra.inmem_vector_store import InMemVectorStore


@pytest.mark.integration
def test_real_dag_with_registered_ops_generates_relations(monkeypatch, tmp_path: Path):
    video_path = Path("demo/data/Jian.mp4")
    if not video_path.exists():
        pytest.skip("demo/data/Jian.mp4 not present; skip real DAG test")

    # offline-friendly
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    monkeypatch.setenv("NO_PROXY", "*")

    # Fresh operator registry for this test
    operators.clear_operators()
    from modules.memorization_agent.ops import videograph as vg_mod

    # Vision/operator stub: build VG nodes and detections, but run through real pipeline steps
    def _vision_op(ctx: Dict[str, Any]) -> Dict[str, Any]:
        vg = ctx.get("vg") or vg_mod.VideoGraph()
        ctx["vg"] = vg
        face_id = vg.add_img_node({"contents": ["face_jian"], "embeddings": []})
        voice_id = vg.add_voice_node({"contents": ["voice_jian"], "embeddings": []})
        scene_id = vg.add_semantic_node({"contents": ["客厅"], "entity_type": "scene", "scene": "living_room", "clip_id": 0})
        obj_id = vg.add_semantic_node({"contents": ["沙发"], "entity_type": "object", "clip_id": 0})
        # return minimal vision context
        return {
            "id2faces": {face_id: [{"matched_node": face_id, "frame_id": 0}]},
            "semantic_nodes": [
                {"node_id": scene_id, "clip_id": 0},
                {"node_id": obj_id, "clip_id": 0},
            ],
            # expose vg for later steps (step_vision doesn't merge, so mutate ctx)
        }

    def _audio_op(ctx: Dict[str, Any]) -> Dict[str, Any]:
        vg = ctx.get("vg")
        if vg is None:
            vg = vg_mod.VideoGraph()
            ctx["vg"] = vg
        # ensure voice node exists (reuse if created in vision)
        voice_ids = [nid for nid, n in vg.nodes.items() if getattr(n, "type", None) == "voice"]
        if not voice_ids:
            voice_ids = [vg.add_voice_node({"contents": ["voice_jian"], "embeddings": []})]
        vid = voice_ids[0]
        return {"id2audios": {vid: [{"matched_node": vid, "start_time": "00:00", "end_time": "00:02", "asr": "你好"}]}}

    operators.register_operator("vision", _vision_op)
    operators.register_operator("audio", _audio_op)

    vec = InMemVectorStore({})
    gra = InMemGraphStore({})
    aud = AuditStore()
    svc = MemoryService(vec, gra, aud)
    mapper = VideoGraphMapper()
    # offline-friendly lightweight embedders to avoid remote downloads and large tensors
    mapper._text_embed = lambda _txt: [0.0] * 768
    mapper._img_embed = lambda _img: [0.0] * 512
    mapper._audio_embed = lambda _aud: [0.0] * 192

    cfg = OrchestratorConfig(
        concurrency=1,
        parallel_videos=1,
        max_retries=1,
        cache_dir=str(tmp_path / ".cache"),
        artifacts_dir=str(tmp_path / ".artifacts"),
        summary_enabled=False,
    )
    orch = Orchestrator(cfg)

    defaults = {"user_id": ["u-real"], "memory_domain": "demo", "run_id": "run-real"}

    async def _write_memory(ctx: Dict[str, Any]) -> Dict[str, Any]:
        vg = ctx["vg"]
        # reinforce edges for mapping coverage (episodic->semantic & voice->face)
        epis = [nid for nid, n in vg.nodes.items() if getattr(n, "type", None) == "episodic"]
        sems = [(nid, n) for nid, n in vg.nodes.items() if getattr(n, "type", None) == "semantic"]
        faces = [nid for nid, n in vg.nodes.items() if getattr(n, "type", None) == "img"]
        voices = [nid for nid, n in vg.nodes.items() if getattr(n, "type", None) == "voice"]
        for e in epis:
            for sid, s in sems:
                # basic clip match if available
                clip_e = (getattr(vg.nodes[e], "metadata", {}) or {}).get("clip_id")
                clip_s = (getattr(s, "metadata", {}) or {}).get("clip_id")
                if clip_s is not None and clip_e is not None and int(clip_s) != int(clip_e):
                    continue
                vg.add_edge(e, sid)
        for v in voices:
            for f in faces:
                vg.add_edge(v, f)
        entries, edges = mapper.map(vg, defaults=defaults)
        await svc.write(entries, edges)
        return {"written": len(entries), "edges": edges}

    def _report(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True, "written": ctx["results"]["write_memory"]["written"]}

    # Use real pipeline steps for probe/slice/fusion; build_graph omitted to avoid double mapping
    orch.define_dag(
        [
            ("probe", steps.step_probe, []),
            ("slice", steps.step_slice, ["probe"]),
            ("vision", steps.step_vision, ["slice"]),
            ("audio", steps.step_audio, ["slice"]),
            ("fusion", steps.step_fusion, ["vision", "audio"]),
            ("write_memory", _write_memory, ["fusion"]),
            ("report", _report, ["write_memory"]),
        ]
    )

    try:
        res = asyncio.run(orch._run_dag(str(video_path), routing_ctx=defaults))
        assert res["ok"] is True

        # Validate relations produced and three-key metadata persisted
        edges: List[Any] = res["results"]["write_memory"]["edges"]
        rels = {ed.rel_type for ed in edges}
        assert {"appears_in", "said_by", "located_in", "describes"}.intersection(rels)

        stored = vec.dump()
        assert stored
        for e in stored.values():
            md = e.metadata
            # character entities may be synthesized post-write; skip them for scope check
            if md.get("entity_type") == "character":
                continue
            assert md.get("memory_domain") == "demo"
            assert "u-real" in (md.get("user_id") or [])
            assert md.get("run_id") == "run-real"
    finally:
        # cleanup registry for other tests
        operators.clear_operators()
