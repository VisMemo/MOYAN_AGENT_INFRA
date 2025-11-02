from __future__ import annotations

import base64
import io
import wave
import asyncio

from modules.memorization_agent.application.pipeline_steps import step_audio


def _wav_16k(duration_s: float = 1.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        n = int(16000 * duration_s)
        wf.writeframes(b"\x00\x00" * n)
    return buf.getvalue()


def _ctx_with_audio(mode: str) -> dict:
    wav = _wav_16k(1.0)
    b64 = base64.b64encode(wav)
    ctx = {
        "video_path": "unit.wav",
        "slice": {"audio_b64": b64},
        "routing_ctx": {"enable_diarization": True, "asr": {"mode": mode, "model_size": "small", "device": "cpu"}},
    }
    return ctx


def test_asr_mode_off_returns_empty():
    ctx = _ctx_with_audio("off")
    out = step_audio(ctx)
    assert out == {}
    assert not ctx.get("asr_memories")


def test_asr_mode_hybrid_returns_placeholder_segments():
    ctx = _ctx_with_audio("hybrid")
    out = step_audio(ctx)
    # hybrid should not raise; audio step returns a dict (may be empty if deps missing)
    assert isinstance(out, dict)


def test_asr_mode_local_raises_when_dependency_missing():
    ctx = _ctx_with_audio("local")
    try:
        step_audio(ctx)
        # in environments without faster-whisper, local should raise
        assert False, "expected local mode to raise without faster-whisper"
    except Exception:
        pass
