from __future__ import annotations

import asyncio
import types
import sys

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.ops import videograph as vg_mod


async def _run_step_audio_with_stub(monkeypatch):
    # stub process_voices to avoid heavy deps
    async_called = {"called": False}

    def _stub_process_voices(vg, audio_b64, video_b64, save_path, preprocessing=None, rctx=None):  # noqa: ARG001
        async_called["called"] = True
        # one voice node id=1 with a short asr segment
        return {1: [{"start_time": "00:00", "end_time": "00:01", "asr": "hello"}]}

    vg = vg_mod.VideoGraph()
    # ensure node id=1 exists
    vg.add_voice_node({"embeddings": [], "contents": [""]})  # id 0
    vg.add_voice_node({"embeddings": [], "contents": [""]})  # id 1

    ctx = {
        "vg": vg,
        "slice": {
            "audio_b64": "Zg==",  # dummy base64
            "segments": [{"index": 0, "start": 0.0, "end": 5.0}],
        },
        "routing_ctx": {
            "enable_diarization": True,  # CRITICAL: enable audio processing
        },
        # inject override to bypass heavy import
        "voice_processing_override": _stub_process_voices,
    }
    out = steps.step_audio(ctx)
    # step_audio is sync function returning dict
    assert isinstance(out, dict)
    # backfill: node 1 should have timestamp and clip_id
    md = vg.nodes[1].metadata
    assert md.get("timestamp") == 0.0
    assert md.get("clip_id") == 0
    # ctx should have derived asr_memories
    assert ctx.get("asr_memories") and ctx["asr_memories"][0]["text"] == "hello"


def test_step_audio_backfills_voice_metadata(monkeypatch):
    asyncio.get_event_loop().run_until_complete(_run_step_audio_with_stub(monkeypatch))
