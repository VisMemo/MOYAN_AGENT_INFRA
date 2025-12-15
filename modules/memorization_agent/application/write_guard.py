from __future__ import annotations

from typing import Any, Dict, List, Set

from modules.memorization_agent.application import metrics

# Allowed relationship types for Memory writes
REL_WHITELIST: Set[str] = {
    "appears_in",
    "said_by",
    "describes",
    "located_in",
    "executed",
    "temporal_next",
    "co_occurs",
    "after",
    "occurs_at",
}


def validate_three_keys(defaults: Dict[str, Any]) -> None:
    """Ensure three-key scope is present before writing to Memory."""
    uid = defaults.get("user_id")
    domain = defaults.get("memory_domain")
    run_id = defaults.get("run_id")
    if not uid:
        metrics.inc("memorization_guard_rejections_total", labels={"reason": "missing_user_id"})
        raise ValueError("missing user_id for memory write")
    if not domain:
        metrics.inc("memorization_guard_rejections_total", labels={"reason": "missing_memory_domain"})
        raise ValueError("missing memory_domain for memory write")
    if not run_id:
        metrics.inc("memorization_guard_rejections_total", labels={"reason": "missing_run_id"})
        raise ValueError("missing run_id for memory write")


def guard_entries_edges(entries: List[Any], edges: List[Any], defaults: Dict[str, Any]) -> None:
    """Guard Memory writes: enforce three-keys and relation whitelist."""
    validate_three_keys(defaults)
    for e in entries:
        md = getattr(e, "metadata", {}) or {}
        if not md.get("user_id"):
            metrics.inc("memorization_guard_rejections_total", labels={"reason": "entry_missing_user_id"})
            raise ValueError(f"entry {getattr(e, 'id', '')} missing user_id")
        if not md.get("memory_domain"):
            metrics.inc("memorization_guard_rejections_total", labels={"reason": "entry_missing_memory_domain"})
            raise ValueError(f"entry {getattr(e, 'id', '')} missing memory_domain")
        if not md.get("run_id"):
            metrics.inc("memorization_guard_rejections_total", labels={"reason": "entry_missing_run_id"})
            raise ValueError(f"entry {getattr(e, 'id', '')} missing run_id")
    for ed in edges:
        rel = getattr(ed, "rel_type", None)
        if rel not in REL_WHITELIST:
            metrics.inc("memorization_guard_rejections_total", labels={"reason": "rel_not_whitelisted"})
            raise ValueError(
                f"edge {getattr(ed, 'src_id', '?')}->{getattr(ed, 'dst_id', '?')} has invalid rel_type={rel}"
            )
        metrics.inc("memorization_guard_relation_total", labels={"rel": str(rel)})
    metrics.inc("memorization_guard_writes_total", labels={"status": "accepted"})
