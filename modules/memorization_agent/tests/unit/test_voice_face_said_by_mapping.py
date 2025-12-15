from __future__ import annotations

import asyncio

from modules.memorization_agent.application.pipeline_steps import step_fusion
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.infra.inmem_vector_store import InMemVectorStore
from modules.memory.infra.inmem_graph_store import InMemGraphStore
from modules.memory.infra.audit_store import AuditStore
from modules.memory.application.service import MemoryService


async def test_voice_face_cooccurrence_yields_character_and_said_by(monkeypatch):
    ctx = {
        "routing_ctx": {"user_id": ["u"], "memory_domain": "g", "run_id": "r"},
        "slice": {"segments": [
            {"index": 0, "start": 0.0, "end": 5.0, "frame_start": 0, "frame_end": 9, "frame_count": 10},
        ]}
    }
    from modules.memorization_agent.ops import videograph as vg_mod
    vg = vg_mod.VideoGraph()
    ctx["vg"] = vg
    # 用 VideoGraph 的公开 API 创建节点，避免 next_node_id 冲突覆盖（这是用户真实路径）。
    face_id = vg.add_img_node({"contents": ["f1"], "embeddings": []})
    voice_id = vg.add_voice_node({"contents": ["hello"], "embeddings": []})
    # vision/audio detections
    ctx["vision"] = {"id2faces": {face_id: [{"matched_node": face_id, "frame_id": 2}]}, "semantic_nodes": []}
    ctx["audio"] = {"id2audios": {voice_id: [{"matched_node": voice_id, "start_time": "00:00", "end_time": "00:03", "asr": "hi"}]}}

    step_fusion(ctx)
    assert ctx.get("voice_face_counts")
    assert getattr(ctx["vg"], "character_mappings", {})

    # step_fusion 已经创建 episodic→(face/voice) 边；这里只补充 voice→face 边用于 said_by 推断路径。
    vg.add_edge(voice_id, face_id)

    # mapper.map() is the real contract boundary that produces MemoryEntry/Edge
    entries, edges = VideoGraphMapper().map(vg, defaults=ctx["routing_ctx"])
    # there should be a said_by edge from episodic to voice and appears_in from episodic to face
    rels = {ed.rel_type for ed in edges}
    assert "said_by" in rels
    assert "appears_in" in rels
    # character_id should propagate to mapped entries when character_mappings present
    has_char = any("character_id" in (e.metadata or {}) for e in entries if e.modality in ("image", "audio"))
    assert has_char

    # write using InMem stores should succeed (guarded)
    svc = MemoryService(InMemVectorStore({}), InMemGraphStore({}), AuditStore())
    await svc.write(entries, edges)
