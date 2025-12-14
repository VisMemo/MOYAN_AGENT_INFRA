from __future__ import annotations

from typing import Any, Dict, Iterable


def apply_person_name_overrides(entities: Iterable[Any], overrides: Dict[str, str]) -> None:
    if not overrides:
        return
    for ent in entities:
        try:
            if getattr(ent, "type", None) != "PERSON":
                continue
            pid = getattr(ent, "id", None)
            if not pid:
                continue
            name = overrides.get(str(pid))
            if not name:
                continue
            ent.manual_name = str(name)
        except Exception:
            continue


__all__ = ["apply_person_name_overrides"]

