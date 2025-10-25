from __future__ import annotations

"""Path-based routing rules to derive default memory_domain/user_id additions."""

from dataclasses import dataclass
from typing import List, Dict, Any


@dataclass
class PathRule:
    if_path_prefix: str
    memory_domain: str | None = None
    user_id_append: List[str] | None = None


def apply_routing(rules: List[PathRule], video_path: str) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for r in rules:
        if video_path.startswith(r.if_path_prefix):
            if r.memory_domain is not None:
                out["memory_domain"] = r.memory_domain
            if r.user_id_append:
                out.setdefault("user_id", [])
                out["user_id"] = list(set(out["user_id"]) | set(r.user_id_append))
            break
    return out

