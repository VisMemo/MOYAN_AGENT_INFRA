from __future__ import annotations

import hashlib
from typing import Iterable, List, Mapping, Tuple

from modules.memory.contracts.graph_models import PendingEquiv


def _stable_id(*parts: str) -> str:
    raw = "|".join([p for p in parts if p])
    h = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]
    return f"peq_{h}"


def build_pending_equivs_from_character_mappings(
    *,
    tenant_id: str,
    character_mappings: Mapping[str, Iterable[str]] | None,
) -> List[PendingEquiv]:
    """Build identity registry pending records from character mappings.

    This implements the v1.0 idea of EQUIV_PENDING without forcing hard merges:
    - entity_id: person::<tenant>::<character_id>
    - candidate_id: raw tag like face_12 / voice_3 / name_xxx
    """

    out: List[PendingEquiv] = []
    if not character_mappings:
        return out

    for character_id, tags in character_mappings.items():
        cid = str(character_id).strip()
        if not cid:
            continue
        person_id = f"person::{tenant_id}::{cid}"
        for tag in tags or []:
            t = str(tag).strip()
            if not t:
                continue
            conf = 0.5
            if t.startswith("face_"):
                conf = 0.7
            elif t.startswith("voice_"):
                conf = 0.6
            peq_id = _stable_id(tenant_id, person_id, t)
            out.append(
                PendingEquiv(
                    id=peq_id,
                    tenant_id=tenant_id,
                    entity_id=person_id,
                    candidate_id=t,
                    confidence=conf,
                    status="pending",
                )
            )
    return out


__all__ = ["build_pending_equivs_from_character_mappings"]

