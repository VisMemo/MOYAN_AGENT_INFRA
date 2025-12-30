from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Mapping, Optional, Sequence, Tuple

from modules.memorization_agent.adapters.sqlite_identity_registry import SqliteIdentityRegistry
from modules.memorization_agent.domain.models import GraphEvidence


@dataclass
class PersonIdInfo:
    """Resolved person ID with associated embeddings."""
    person_id: str
    face_embedding: Optional[List[float]] = None
    voice_embedding: Optional[List[float]] = None


def _mean_embedding(vectors: Sequence[Tuple[float, ...]]) -> Tuple[float, ...] | None:
    if not vectors:
        return None
    dim = len(vectors[0])
    if dim <= 0:
        return None
    sums = [0.0] * dim
    used = 0
    for v in vectors:
        if len(v) != dim:
            continue
        used += 1
        for i in range(dim):
            sums[i] += float(v[i])
    if used <= 0:
        return None
    inv = 1.0 / float(used)
    return tuple(x * inv for x in sums)


def _normalize_voice_tag(value: object) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if s.startswith("voice_"):
        return s
    if s.isdigit():
        return f"voice_{s}"
    return f"voice_{s}"


async def resolve_person_id_map(
    *,
    tenant_id: str,
    evidences: Sequence[GraphEvidence],
    character_mappings: Mapping[str, Iterable[str]] | None,
    registry: SqliteIdentityRegistry,
    face_cosine_threshold: float = 0.75,
    voice_cosine_threshold: float = 0.85,
    return_embeddings: bool = False,
) -> Dict[str, str] | Dict[str, PersonIdInfo]:
    """Resolve per-video face/voice tags to tenant-global stable person_ids.

    Inputs:
    - face tag: usually `face_<vg_node_id>` or `cluster_<n>` from VisionExtractor extras.cluster_id
    - voice tag: `voice_<vg_node_id>` from AudioExtractor extras.voice_tag / speaker_id
    - character_mappings: cooccurrence-based grouping (`auto_char_face_* -> [face_*, voice_*]`)
    - return_embeddings: if True, return Dict[str, PersonIdInfo] with embeddings

    Output:
    - tag -> person_id mapping (or PersonIdInfo if return_embeddings=True)
    - person_id format is stable: `person::<tenant>::<uuid>`
    """

    face_by_tag: dict[str, list[tuple[float, ...]]] = {}
    voice_by_tag: dict[str, list[tuple[float, ...]]] = {}

    for ev in evidences:
        try:
            subtype = (ev.subtype or "").lower()
            emb = ev.embedding
            if not emb:
                continue
            if subtype == "face":
                tag = None
                try:
                    tag = str((ev.extras or {}).get("cluster_id") or "").strip()
                except Exception:
                    tag = None
                if tag:
                    face_by_tag.setdefault(tag, []).append(tuple(float(x) for x in emb))
            elif subtype == "voice":
                tag = None
                try:
                    tag = (ev.extras or {}).get("voice_tag")
                except Exception:
                    tag = None
                tag_norm = _normalize_voice_tag(tag or (ev.extras or {}).get("speaker_id"))
                if tag_norm:
                    voice_by_tag.setdefault(tag_norm, []).append(tuple(float(x) for x in emb))
        except Exception:
            continue

    face_proto = {k: _mean_embedding(v) for k, v in face_by_tag.items()}
    voice_proto = {k: _mean_embedding(v) for k, v in voice_by_tag.items()}

    out: Dict[str, str] = {}
    # Track embeddings per person_id for return_embeddings mode
    pid_face_vecs: Dict[str, List[Tuple[float, ...]]] = {}
    pid_voice_vecs: Dict[str, List[Tuple[float, ...]]] = {}

    async def _assign(tags: Iterable[str]) -> Tuple[str | None, Tuple[float, ...] | None, Tuple[float, ...] | None]:
        face_vecs = [face_proto.get(t) for t in tags if face_proto.get(t) is not None]
        voice_vecs = [voice_proto.get(t) for t in tags if voice_proto.get(t) is not None]
        face_vec = _mean_embedding([v for v in face_vecs if v is not None]) if face_vecs else None
        voice_vec = _mean_embedding([v for v in voice_vecs if v is not None]) if voice_vecs else None
        if face_vec is None and voice_vec is None:
            return None, None, None
        pid = await registry.match_or_create(
            tenant_id=str(tenant_id),
            face_embedding=face_vec,
            voice_embedding=voice_vec,
            face_cosine_threshold=float(face_cosine_threshold),
            voice_cosine_threshold=float(voice_cosine_threshold),
        )
        return pid, face_vec, voice_vec

    # 1) Prefer character_mappings so voice+face cooccurrence stays unified.
    for _char, tags in (character_mappings or {}).items():
        try:
            tag_list = [str(t).strip() for t in (tags or []) if str(t).strip()]
        except Exception:
            tag_list = []
        if not tag_list:
            continue
        pid, face_vec, voice_vec = await _assign(tag_list)
        if not pid:
            continue
        for t in tag_list:
            if t not in out:
                out[t] = pid
        # Collect embeddings for this person_id
        if face_vec:
            pid_face_vecs.setdefault(pid, []).append(face_vec)
        if voice_vec:
            pid_voice_vecs.setdefault(pid, []).append(voice_vec)

    # 2) Any remaining face tags: match individually.
    for tag, vec in face_proto.items():
        if not tag or vec is None or tag in out:
            continue
        pid = await registry.match_or_create(
            tenant_id=str(tenant_id),
            face_embedding=vec,
            voice_embedding=None,
            face_cosine_threshold=float(face_cosine_threshold),
            voice_cosine_threshold=float(voice_cosine_threshold),
        )
        out[tag] = pid
        pid_face_vecs.setdefault(pid, []).append(vec)

    # 3) Any remaining voice tags: match individually.
    for tag, vec in voice_proto.items():
        if not tag or vec is None or tag in out:
            continue
        pid = await registry.match_or_create(
            tenant_id=str(tenant_id),
            face_embedding=None,
            voice_embedding=vec,
            face_cosine_threshold=float(face_cosine_threshold),
            voice_cosine_threshold=float(voice_cosine_threshold),
        )
        out[tag] = pid
        pid_voice_vecs.setdefault(pid, []).append(vec)

    if not return_embeddings:
        return out

    # Build PersonIdInfo with aggregated embeddings per person_id
    out_with_info: Dict[str, PersonIdInfo] = {}
    for tag, pid in out.items():
        if tag in out_with_info:
            continue
        face_emb = _mean_embedding(pid_face_vecs.get(pid, []))
        voice_emb = _mean_embedding(pid_voice_vecs.get(pid, []))
        out_with_info[tag] = PersonIdInfo(
            person_id=pid,
            face_embedding=list(face_emb) if face_emb else None,
            voice_embedding=list(voice_emb) if voice_emb else None,
        )
    return out_with_info


__all__ = ["resolve_person_id_map", "PersonIdInfo"]

