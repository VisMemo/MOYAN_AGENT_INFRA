from __future__ import annotations

from typing import Any, Dict, Iterable, List, Mapping, Tuple

from modules.memory.contracts.graph_models import Entity as GEntity
from modules.memory.contracts.graph_models import GraphEdge as GEdge
from modules.memory.contracts.graph_models import UtteranceEvidence as GUtterance


def _normalize_voice_tag(value: Any) -> str | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    if s.startswith("voice_"):
        return s
    # tolerate numeric ids
    if s.isdigit():
        return f"voice_{s}"
    return s


def _person_id(tenant_id: str | None, character_id: str) -> str:
    tenant = str(tenant_id or "default")
    return f"person::{tenant}::{character_id}"

def _unknown_speaker_person_id(tenant_id: str | None) -> str:
    tenant = str(tenant_id or "default")
    return f"person::{tenant}::unknown_speaker"


def build_person_entities_and_edges(
    *,
    tenant_id: str | None,
    character_mappings: Mapping[str, Iterable[str]] | None,
    utterances: List[GUtterance],
    existing_entities: List[GEntity] | None = None,
) -> Tuple[List[GEntity], List[GEdge]]:
    """Build PERSON entities and link utterances based on voice↔character mappings.

    - Person entity id is stable: person::<tenant>::<character_id>
    - Adds:
      - UtteranceEvidence -> Entity(Person) : SPOKEN_BY
    """

    char_map = dict(character_mappings or {})
    existing_entities = list(existing_entities or [])
    existing_ids = {e.id for e in existing_entities if getattr(e, "id", None)}

    # Build voice_tag -> person_id(s) index (support multiple candidates)
    voice_to_people: Dict[str, List[str]] = {}
    person_ids: Dict[str, str] = {}
    for character_id, tags in char_map.items():
        try:
            cid = str(character_id).strip()
        except Exception:
            continue
        if not cid:
            continue
        pid = _person_id(tenant_id, cid)
        person_ids[cid] = pid
        for tag in tags or []:
            t = _normalize_voice_tag(tag)
            if not t:
                continue
            if t.startswith("voice_"):
                voice_to_people.setdefault(t, [])
                if pid not in voice_to_people[t]:
                    voice_to_people[t].append(pid)

    new_entities: List[GEntity] = []
    for cid, pid in person_ids.items():
        if pid in existing_ids:
            continue
        new_entities.append(
            GEntity(
                id=pid,
                tenant_id=tenant_id,
                type="PERSON",
                cluster_label=str(cid),
                manual_name=None,
            )
        )
        existing_ids.add(pid)

    edges: List[GEdge] = []
    edge_keys: set[tuple[str, str, str]] = set()

    def _add_edge(src_id: str, dst_id: str, rel_type: str, *, confidence: float | None = None) -> None:
        k = (src_id, dst_id, rel_type)
        if k in edge_keys:
            return
        edges.append(
            GEdge(
                src_id=src_id,
                dst_id=dst_id,
                rel_type=rel_type,
                tenant_id=tenant_id,
                src_type="UtteranceEvidence",
                dst_type="Entity",
                layer="identity",
                role="speaker",
                confidence=confidence,
            )
        )
        edge_keys.add(k)

    for utt in utterances:
        try:
            voice_tag = _normalize_voice_tag(getattr(utt, "speaker_track_id", None))
            if not voice_tag:
                continue
            pids = voice_to_people.get(voice_tag) or []
            if pids:
                conf = 1.0 / float(len(pids)) if len(pids) > 0 else None
                for pid in pids:
                    _add_edge(str(utt.id), pid, "SPOKEN_BY", confidence=conf)
                continue

            # No resolved identity: bind to UnknownSpeaker placeholder (doc allows this).
            unknown_pid = _unknown_speaker_person_id(tenant_id)
            if unknown_pid not in existing_ids:
                new_entities.append(
                    GEntity(
                        id=unknown_pid,
                        tenant_id=tenant_id,
                        type="PERSON",
                        cluster_label="UnknownSpeaker",
                        manual_name=None,
                    )
                )
                existing_ids.add(unknown_pid)
            _add_edge(str(utt.id), unknown_pid, "SPOKEN_BY", confidence=0.1)
        except Exception:
            continue

    return new_entities, edges


__all__ = ["build_person_entities_and_edges"]
