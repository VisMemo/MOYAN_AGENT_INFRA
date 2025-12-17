from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Sequence

from modules.memorization_agent.domain.models import GraphEvidence
from modules.memorization_agent.domain.stable_ids import stable_voice_evidence_id


def _parse_timecode(tc: str | None) -> float | None:
    if not tc:
        return None
    try:
        parts = tc.split(":")
        if len(parts) == 2:
            minutes = float(parts[0])
            seconds = float(parts[1])
            return minutes * 60.0 + seconds
        if len(parts) == 3:
            hours = float(parts[0])
            minutes = float(parts[1])
            seconds = float(parts[2])
            return hours * 3600.0 + minutes * 60.0 + seconds
    except Exception:
        return None
    return None


@dataclass
class AudioExtractionResult:
    id2audios: Dict[str, List[Dict[str, Any]]] = field(default_factory=dict)
    evidences: List[GraphEvidence] = field(default_factory=list)

    def to_context(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {"id2audios": self.id2audios}
        if self.evidences:
            out["evidences"] = self.evidences
        return out


class AudioExtractor:
    """Thin wrapper over ops.voice_processing that yields immutable evidences."""

    def __init__(self, voice_processor=None) -> None:
        if voice_processor is None:
            from modules.memorization_agent.ops import voice_processing as _vp

            voice_processor = _vp.process_voices
        self._voice_processor = voice_processor

    def extract(
        self,
        *,
        vg: Any,
        audio_b64: bytes | str,
        video_b64: bytes | str | None,
        cache_path: str,
        segments: Sequence[Mapping[str, Any]],
        routing_ctx: Mapping[str, Any] | None = None,
    ) -> AudioExtractionResult:
        source_id = "unknown"
        try:
            if segments:
                source_id = str(segments[0].get("source_id") or source_id)
        except Exception:
            source_id = "unknown"

        id2audios = self._voice_processor(
            vg,
            audio_b64,
            video_b64,
            cache_path,
            preprocessing=[],
            rctx=dict(routing_ctx or {}),
        )

        evidences: list[GraphEvidence] = []
        for voice_id, entries in (id2audios or {}).items():
            for idx, item in enumerate(entries or []):
                start_sec = _parse_timecode(item.get("start_time"))
                end_sec = _parse_timecode(item.get("end_time"))
                seg_id = None
                for seg in segments:
                    try:
                        s = float(seg.get("start", 0.0))
                        e = float(seg.get("end", s))
                        if start_sec is not None and s <= start_sec <= e:
                            seg_id = seg.get("segment_id") or seg.get("id")
                            break
                    except Exception:
                        continue
                voice_tag = None
                try:
                    s = str(voice_id).strip()
                    if s:
                        voice_tag = s if s.startswith("voice_") else f"voice_{s}"
                except Exception:
                    voice_tag = None
                emb = item.get("embedding")
                try:
                    if isinstance(emb, (list, tuple)) and emb:
                        emb_val = tuple(float(x) for x in emb)
                    else:
                        emb_val = None
                except Exception:
                    emb_val = None
                ev_id = stable_voice_evidence_id(
                    source_id=source_id,
                    segment_id=str(seg_id) if seg_id is not None else None,
                    speaker_id=voice_tag or voice_id,
                    t_start=start_sec,
                    t_end=end_sec,
                    text=item.get("asr"),
                )
                evidences.append(
                    GraphEvidence(
                        id=ev_id,
                        segment_id=seg_id,
                        source_id=source_id,
                        algorithm="voice_processing",
                        algorithm_version="v1",
                        confidence=float(item.get("score") or 0.0),
                        modality="audio",
                        embedding=emb_val,
                        bbox=None,
                        offset_in_segment=start_sec,
                        text=item.get("asr"),
                        subtype="voice",
                        extras={
                            "speaker_id": voice_id,
                            "voice_tag": voice_tag,
                            "start_time": start_sec,
                            "end_time": end_sec,
                        },
                    )
                )

        return AudioExtractionResult(id2audios=id2audios or {}, evidences=evidences)


__all__ = ["AudioExtractor", "AudioExtractionResult"]
