from __future__ import annotations

import base64
import io
import time
from typing import Any, Dict, List

from pydub import AudioSegment  # type: ignore


def _make_wav_b64_ms(ms: int = 100, rate: int = 16000) -> bytes:
    seg = AudioSegment.silent(duration=ms, frame_rate=rate)
    buf = io.BytesIO()
    seg.export(buf, format="wav")
    return base64.b64encode(buf.getvalue())


def test_asr_adaptive_hybrid(monkeypatch):
    import modules.memorization_agent.ops.voice_processing as vp

    calls: List[str] = []

    def fake_transcribe(audio_b64: bytes, *, language=None, model_size: str = "small", device: str = "auto", max_segment_s: float = 15.0, strict: bool = False) -> List[Dict[str, Any]]:  # type: ignore[no-redef]
        calls.append(model_size)
        # slow for 'slow', fast for others
        if model_size == "slow":
            time.sleep(0.05)  # 50ms
        # always return one segment 0..1s
        return [{"start_time": "00:00", "end_time": "00:01", "asr": "ok"}]

    monkeypatch.setattr(vp, "transcribe_audio_b64", fake_transcribe)

    audio_b64 = _make_wav_b64_ms(100)  # 100ms duration
    rctx = {
        "asr": {
            "mode": "hybrid",
            "model_size": "slow",
            "fallback_model": "fast",
            "device": "auto",
            "max_segment_s": 15,
            "rtf_threshold": 0.1,  # 50ms/100ms = 0.5 > 0.1 triggers adapt
        }
    }
    segs, used = vp.asr_transcribe_with_adapt(audio_b64, rctx=rctx)
    assert segs and used == "fast"
    assert calls[0] == "slow" and calls[-1] == "fast"

