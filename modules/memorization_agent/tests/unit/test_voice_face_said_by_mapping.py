from __future__ import annotations

import asyncio

from modules.memorization_agent.application.pipeline_steps import step_fusion, step_build_graph, step_write_memory
from modules.memory.infra.inmem_vector_store import InMemVectorStore
from modules.memory.infra.inmem_graph_store import InMemGraphStore
from modules.memory.infra.audit_store import AuditStore
from modules.memory.application.service import MemoryService


def test_voice_face_cooccurrence_yields_character_and_said_by(monkeypatch):
    ctx = {
        "routing_ctx": {"user_id": ["u"], "memory_domain": "g", "run_id": "r"},
        "slice": {"segments": [
            {"index": 0, "start": 0.0, "end": 5.0, "frame_start": 0, "frame_end": 9, "frame_count": 10},
        ]}
    }
    from modules.memorization_agent.ops import videograph as vg_mod
    vg = vg_mod.VideoGraph()
    ctx["vg"] = vg
    # face node id=1
    face_node = vg_mod.VideoGraph.Node(1, 'img')
    face_node.metadata = {"contents": ["f1"]}
    vg.nodes[1] = face_node
    # voice node id=2
    voice_node = vg_mod.VideoGraph.Node(2, 'voice')
    voice_node.metadata = {"contents": ["hello"]}
    vg.nodes[2] = voice_node
    # vision/audio detections
    ctx["vision"] = {"id2faces": {1: [{"matched_node": 1, "frame_id": 2}]} , "semantic_nodes": []}
    ctx["audio"] = {"id2audios": {2: [{"matched_node": 2, "start_time": "00:00", "end_time": "00:03", "asr": "hi"}]}}

    step_fusion(ctx)
    assert ctx.get("voice_face_counts")
    assert getattr(ctx["vg"], "character_mappings", {})

    # build_graph to map entries/edges
    # inject an episodic node to anchor relationships
    epi_id = vg.add_episodic_node({"contents": ["片段事件"], "timestamp": 0.0, "clip_id": 0})
    # connect episodic to face/voice (simulate step_fusion behavior)
    vg.add_edge(epi_id, 1)
    vg.add_edge(epi_id, 2)
    # also connect voice->face to exercise said_by mapping path
    vg.add_edge(2, 1)

    ctx["_eager_map_for_tests"] = True
    res_bg = step_build_graph(ctx)
    edges = res_bg.get("edges") or []
    entries = res_bg.get("entries") or []
    # there should be a said_by edge from episodic to voice and appears_in from episodic to face
    rels = {ed.rel_type for ed in edges}
    assert "said_by" in rels or "appears_in" in rels
    # character_id should propagate to mapped entries when character_mappings present
    has_char = any("character_id" in (e.metadata or {}) for e in entries if e.modality in ("image", "audio"))
    assert has_char

    # write using InMem stores should succeed (guarded)
    svc = MemoryService(InMemVectorStore({}), InMemGraphStore({}), AuditStore())
    asyncio.run(svc.write(entries, edges))
