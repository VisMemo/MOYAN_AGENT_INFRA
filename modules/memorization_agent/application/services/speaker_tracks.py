from __future__ import annotations

from typing import Any, Mapping


UNKNOWN_SPEAKER_TRACK_ID = "unknown_speaker"


def infer_speaker_track_id(asr_item: Mapping[str, Any]) -> str:
    """Infer a stable speaker_track_id for UtteranceEvidence.

    Stage-A (no diarization model): we still must emit a deterministic value so that:
    - UtteranceEvidence always counts as Evidence.
    - Person binding (SPOKEN_BY) can either resolve via voice_* tags or fall back to UnknownSpeaker.

    Priority:
    1) explicit speaker_id from ASR/diarization output
    2) voice_id -> voice_<id> (keeps compatibility with vg.character_mappings voice tags)
    3) unknown_speaker
    """

    speaker_id = asr_item.get("speaker_id")
    if speaker_id is not None:
        s = str(speaker_id).strip()
        if s:
            return s

    voice_id = asr_item.get("voice_id")
    if voice_id is not None:
        s = str(voice_id).strip()
        if s:
            if s.startswith("voice_"):
                return s
            if s.isdigit():
                return f"voice_{s}"
            return f"voice_{s}"

    return UNKNOWN_SPEAKER_TRACK_ID


__all__ = ["UNKNOWN_SPEAKER_TRACK_ID", "infer_speaker_track_id"]

