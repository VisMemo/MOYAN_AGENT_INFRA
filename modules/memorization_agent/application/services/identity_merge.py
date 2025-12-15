from __future__ import annotations

from typing import Any, Dict, Iterable, Tuple


def remap_person_ids(
    *,
    edges: Iterable[Any],
    entities: Iterable[Any],
    person_id_map: Dict[str, str],
) -> Tuple[int, int]:
    """Apply canonical person id mapping in-place.

    - Rewrites:
      - Entity(PERSON).id when present in person_id_map
      - Any edge src_id/dst_id that matches mapping
    - Returns (entities_changed, edges_changed)
    """

    entities_changed = 0
    edges_changed = 0
    if not person_id_map:
        return 0, 0

    for ent in entities:
        try:
            if getattr(ent, "type", None) != "PERSON":
                continue
            pid = getattr(ent, "id", None)
            if not pid:
                continue
            new_id = person_id_map.get(str(pid))
            if new_id and new_id != pid:
                ent.id = str(new_id)
                entities_changed += 1
        except Exception:
            continue

    for e in edges:
        try:
            src = getattr(e, "src_id", None)
            dst = getattr(e, "dst_id", None)
            new_src = person_id_map.get(str(src)) if src is not None else None
            new_dst = person_id_map.get(str(dst)) if dst is not None else None
            changed = False
            if new_src and new_src != src:
                e.src_id = str(new_src)
                changed = True
            if new_dst and new_dst != dst:
                e.dst_id = str(new_dst)
                changed = True
            if changed:
                edges_changed += 1
        except Exception:
            continue

    return entities_changed, edges_changed


__all__ = ["remap_person_ids"]

