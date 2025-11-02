from __future__ import annotations

"""
Local ASR (Whisper/faster-whisper) integration with safe fallbacks.

Design goals:
- Prefer faster-whisper if available; otherwise return coarse segments with placeholder text
- Accept base64-encoded WAV bytes (16kHz recommended) and produce [{start_time, end_time, asr}]
- Keep dependencies optional to avoid hard failures in minimal environments
"""

from typing import List, Dict, Any, Optional, Tuple
import base64
import io
import threading


_ASR_CACHE_LOCK = threading.Lock()
# cache key -> WhisperModel
_ASR_MODEL_CACHE: Dict[Tuple[str, str], Any] = {}


def _select_device(device: str) -> str:
    if device in ("cuda", "cpu", "mps"):
        return device
    try:
        import torch  # type: ignore

        if hasattr(torch.backends, "mps") and torch.backends.mps.is_available():
            return "mps"
        if torch.cuda.is_available():
            return "cuda"
    except Exception:
        pass
    return "cpu"


def _get_whisper_model(model_size: str, device: str):
    """Reuse WhisperModel instances to avoid heavy re-initialization."""
    key = (model_size, device)
    with _ASR_CACHE_LOCK:
        if key in _ASR_MODEL_CACHE:
            return _ASR_MODEL_CACHE[key]
        from faster_whisper import WhisperModel  # type: ignore

        # Heuristic: int8 for CPU to save memory, float16 otherwise
        compute_type = "int8" if device == "cpu" else "float16"
        model = WhisperModel(model_size, device=device, compute_type=compute_type)
        _ASR_MODEL_CACHE[key] = model
        return model


def _fmt_ts(sec: float) -> str:
    if sec < 0:
        sec = 0.0
    m = int(sec // 60)
    s = int(sec - m * 60)
    return f"{m:02d}:{s:02d}"


def transcribe_audio_b64(
    audio_b64: bytes,
    *,
    language: Optional[str] = None,
    model_size: str = "small",
    device: str = "auto",
    max_segment_s: float = 15.0,
    strict: bool = False,
) -> List[Dict[str, Any]]:
    """Return list of segments: {start_time: 'MM:SS', end_time: 'MM:SS', asr: str}.

    Fallback behavior:
    - If faster_whisper not installed, derive duration via pydub and return a single segment with placeholder text.
    """
    # Try faster-whisper first
    try:
        import base64, io
        raw = base64.b64decode(audio_b64)
        bio = io.BytesIO(raw)
        dev = _select_device(device)
        model = _get_whisper_model(model_size, dev)
        segments, _info = model.transcribe(
            bio,
            language=language,
            vad_filter=True,
            beam_size=1,
        )
        out: List[Dict[str, Any]] = []
        for seg in segments:
            st = float(getattr(seg, "start", 0.0) or 0.0)
            et = float(getattr(seg, "end", st) or st)
            txt = str(getattr(seg, "text", "")).strip()
            if not txt:
                continue
            out.append({"start_time": _fmt_ts(st), "end_time": _fmt_ts(et), "asr": txt})
        if out:
            return out
    except Exception:
        if strict:
            # when strict, surface error to caller instead of fallback
            raise
        pass

    # Fallback: single segment over full duration, placeholder text
    try:
        from pydub import AudioSegment  # type: ignore

        raw = base64.b64decode(audio_b64)
        bio = io.BytesIO(raw)
        audio = AudioSegment.from_wav(bio)
        dur_s = max(0.0, float(len(audio)) / 1000.0)
        return [{"start_time": _fmt_ts(0.0), "end_time": _fmt_ts(dur_s), "asr": "(audio)"}]
    except Exception:
        # Worst-case fallback
        return [{"start_time": "00:00", "end_time": "00:01", "asr": "(audio)"}]
