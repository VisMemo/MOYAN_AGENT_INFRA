from __future__ import annotations

import base64
import io
import wave

from modules.memorization_agent.ops.asr_local import transcribe_audio_b64


def _make_wav_16k(duration_s: float = 1.0) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)  # 16-bit
        wf.setframerate(16000)
        nframes = int(16000 * duration_s)
        # simple silence
        wf.writeframes(b"\x00\x00" * nframes)
    return buf.getvalue()


def test_asr_local_returns_segments_even_without_whisper():
    wav_bytes = _make_wav_16k(1.0)
    b64 = base64.b64encode(wav_bytes)
    segs = transcribe_audio_b64(b64, model_size="small", device="cpu")
    assert isinstance(segs, list) and segs
    one = segs[0]
    assert set(["start_time", "end_time", "asr"]).issubset(set(one.keys()))

