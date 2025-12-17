from __future__ import annotations

import hashlib
from typing import Any, Sequence


def _canon_part(part: Any) -> str:
    if part is None:
        return ""
    # Distinguish empty string ("") from None/missing.
    # Historical behavior: None -> "" and gets dropped by stable_hash_id's filter.
    # If we keep "" as-is, then text=None and text="" collide. Use a sentinel token for empty strings.
    if isinstance(part, str):
        return "<empty>" if part == "" else part
    if isinstance(part, bool):
        return "1" if part else "0"
    if isinstance(part, int):
        return str(part)
    if isinstance(part, float):
        # Stable enough for timestamps/bboxes while avoiding noisy float repr.
        return f"{part:.3f}"
    if isinstance(part, (list, tuple)):
        return "[" + ",".join(_canon_part(x) for x in part) + "]"
    return str(part)


def stable_hash_id(prefix: str, *parts: Any, digest_len: int = 16) -> str:
    """Return a deterministic id: <prefix>_<sha256(parts)[:digest_len]>."""
    raw = "|".join(p for p in (_canon_part(p) for p in parts) if p)
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[: int(digest_len)]
    return f"{prefix}_{digest}"


def stable_face_evidence_id(
    *,
    source_id: str,
    segment_id: str | None,
    frame_id: int,
    bbox: Sequence[float | int] | None,
) -> str:
    return stable_hash_id("face", source_id, segment_id, frame_id, bbox)


def stable_object_evidence_id(
    *,
    source_id: str,
    segment_id: str | None,
    frame_id: int,
    label: str,
    bbox: Sequence[float | int] | None,
    rank: int | None = None,
) -> str:
    return stable_hash_id("object", source_id, segment_id, frame_id, label, bbox, rank)


def stable_voice_evidence_id(
    *,
    source_id: str,
    segment_id: str | None,
    speaker_id: str | int | None,
    t_start: float | None,
    t_end: float | None,
    text: str | None = None,
) -> str:
    return stable_hash_id("voice", source_id, segment_id, speaker_id, t_start, t_end, text)


def stable_utterance_id(
    *,
    source_id: str,
    segment_id: str | None,
    speaker_track_id: str | None,
    t_start: float | None,
    t_end: float | None,
    raw_text: str,
) -> str:
    return stable_hash_id("utt", source_id, segment_id, speaker_track_id, t_start, t_end, raw_text)


__all__ = [
    "stable_hash_id",
    "stable_face_evidence_id",
    "stable_object_evidence_id",
    "stable_voice_evidence_id",
    "stable_utterance_id",
]
