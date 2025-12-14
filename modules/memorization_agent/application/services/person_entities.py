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
      - UtteranceEvidence -> Person : BELONGS_TO_ENTITY
      - Person -> UtteranceEvidence : SUPPORTED_BY
    """

    char_map = dict(character_mappings or {})
    existing_entities = list(existing_entities or [])
    existing_ids = {e.id for e in existing_entities if getattr(e, "id", None)}

    # Build voice_tag -> person_id index
    voice_to_person: Dict[str, str] = {}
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
                voice_to_person[t] = pid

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

    def _add_edge(src_id: str, dst_id: str, rel_type: str) -> None:
        k = (src_id, dst_id, rel_type)
        if k in edge_keys:
            return
        edges.append(
            GEdge(
                src_id=src_id,
                dst_id=dst_id,
                rel_type=rel_type,
                tenant_id=tenant_id,
                src_type="UtteranceEvidence" if src_id.startswith("utt_") else "Entity",
                dst_type="Entity" if dst_id.startswith("person::") else "UtteranceEvidence",
                layer="identity",
                role="primary",
            )
        )
        edge_keys.add(k)

    for utt in utterances:
        try:
            voice_tag = _normalize_voice_tag(getattr(utt, "speaker_track_id", None))
            if not voice_tag:
                continue
            pid = voice_to_person.get(voice_tag)
            if not pid:
                continue
            _add_edge(str(utt.id), pid, "BELONGS_TO_ENTITY")
            _add_edge(pid, str(utt.id), "SUPPORTED_BY")
        except Exception:
            continue

    return new_entities, edges


__all__ = ["build_person_entities_and_edges"]

