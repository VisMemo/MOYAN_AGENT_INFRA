from __future__ import annotations

import asyncio

from modules.memorization_agent.application.pipeline_steps import step_fusion, step_write_memory


def test_voice_face_cooccurrence_generates_character_mapping(monkeypatch):
    # minimal ctx with segments
    ctx = {
        "routing_ctx": {"user_id": ["u"], "memory_domain": "g", "run_id": "r"},
        "slice": {"segments": [
            {"index": 0, "start": 0.0, "end": 5.0, "frame_start": 0, "frame_end": 9, "frame_count": 10},
        ]}
    }
    # prepare vg and faces/audios
    from modules.memorization_agent.ops import videograph as vg_mod
    vg = vg_mod.VideoGraph()
    ctx["vg"] = vg
    # add a face node id=1 (simulate matched_node=1 appearing in frame range)
    face_node = vg_mod.VideoGraph.Node(1, 'img')
    face_node.metadata = {"contents": ["f"]}
    vg.nodes[1] = face_node
    # step_fusion expects vision/audio dicts
    ctx["vision"] = {"id2faces": {1: [{"matched_node": 1, "frame_id": 2, "extra_data": {"face_detection_score": 1.0, "face_quality_score": 1.0}}]}, "semantic_nodes": []}
    ctx["audio"] = {"id2audios": {2: [{"matched_node": 2, "start_time": "00:00", "end_time": "00:03", "asr": "hi"}]}}

    # run fusion to build vf counts
    step_fusion(ctx)
    assert ctx.get("voice_face_counts")

    # stub memory adapter for write
    class _FakeAdapter:
        async def write(self, entries, edges):
            return {"version": "v1", "count": len(entries)}
        async def link(self, *args, **kwargs):
            return {"ok": True}
        async def update(self, *args, **kwargs):
            return {"ok": True, "version": "v2"}

    ctx["memory_adapter"] = _FakeAdapter()
    # ensure vision/audio context present for write step
    res = asyncio.get_event_loop().run_until_complete(step_write_memory(ctx))
    # character_mappings should be present on vg
    char_map = getattr(ctx["vg"], "character_mappings", {})
    assert char_map, "expected character_mappings created from voice-face counts"

