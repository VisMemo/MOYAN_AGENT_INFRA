from __future__ import annotations

import base64
import io
import wave

import modules.memorization_agent.ops.voice_processing as vp
from modules.memorization_agent.application import pipeline_steps as steps


def _wav_16k(duration_s: float = 1.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(16000)
        n = int(16000 * duration_s)
        wf.writeframes(b"\x00\x00" * n)
    return buf.getvalue()


def test_step_audio_runs_asr_without_diarization(monkeypatch):
    def fake_asr_transcribe_with_adapt(base64_audio: bytes, *, rctx=None):  # noqa: ARG001
        return ([{"start_time": "00:00", "end_time": "00:01", "asr": "hello world"}], "fake")

    monkeypatch.setattr(vp, "asr_transcribe_with_adapt", fake_asr_transcribe_with_adapt)

    ctx = {
        "slice": {
            "audio_b64": base64.b64encode(_wav_16k(1.0)),
            "segments": [{"index": 0, "start": 0.0, "end": 5.0}],
        },
        "routing_ctx": {
            "enable_diarization": False,
            "asr": {"mode": "hybrid"},
        },
    }

    out = steps.step_audio(ctx)
    assert out.get("asr_only") is True
    assert (ctx.get("_diag") or {}).get("audio_path") == "asr_only"
    assert ctx.get("asr_memories") and ctx["asr_memories"][0]["text"] == "hello world"

