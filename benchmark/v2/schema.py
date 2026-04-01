from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class TkgKnowledgeItem:
    """Minimal schema for V2 TKG knowledge extraction output.

    This is intentionally small:
    - `statement` is the human-readable summary (used for QA and optional indexing).
    - `source_turn_ids` is mandatory for traceability (Knowledge ↔ turns).
    - `speaker` is best-effort; downstream graph build can re-derive speaker from turns.
    """

    statement: str
    fact_type: str = "fact"
    scope: str = "permanent"
    status: str = "n/a"
    importance: str = "medium"
    speaker: str = "Unknown"
    source_turn_ids: List[str] = None  # type: ignore[assignment]
    mentions: List[str] = None  # type: ignore[assignment]
    temporal_grounding: List[Dict[str, Any]] = None  # type: ignore[assignment]
    rationale: Optional[str] = None


def knowledge_item_from_dict(d: Dict[str, Any]) -> Optional[TkgKnowledgeItem]:
    if not isinstance(d, dict):
        return None
    statement = str(d.get("statement") or "").strip()
    if not statement:
        return None
    stids = d.get("source_turn_ids") or []
    if not isinstance(stids, list) or not [x for x in stids if str(x).strip()]:
        # Traceability is the core contract for TKG cognition layer.
        return None
    return TkgKnowledgeItem(
        statement=statement,
        fact_type=str(d.get("fact_type") or d.get("type") or "fact"),
        scope=str(d.get("scope") or "permanent"),
        status=str(d.get("status") or "n/a"),
        importance=str(d.get("importance") or "medium"),
        speaker=str(d.get("speaker") or "Unknown"),
        source_turn_ids=[str(x).strip() for x in stids if str(x).strip()],
        mentions=list(d.get("mentions") or []) if isinstance(d.get("mentions"), list) else [],
        temporal_grounding=list(d.get("temporal_grounding") or []) if isinstance(d.get("temporal_grounding"), list) else [],
        rationale=(str(d.get("rationale")).strip() if d.get("rationale") else None),
    )


__all__ = ["TkgKnowledgeItem", "knowledge_item_from_dict"]

