from __future__ import annotations

"""
Rule-based merge decision (minimal, non-LLM).

Given existing entries (same domain and overlapping user), and a new entry,
decide whether to ADD a new one, UPDATE an existing one, or REINFORCE
an existing one (near-duplicate evidence).

This module only makes suggestions. The pipeline keeps safe-by-default
and does not auto-apply decisions.
"""

from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple
import difflib

from modules.memory import MemoryEntry


@dataclass
class MergeDecision:
    action: str  # 'ADD' | 'UPDATE' | 'REINFORCE'
    score: float
    reason: str
    target_id: Optional[str] = None  # existing entry id if UPDATE/REINFORCE


def _norm_text(e: MemoryEntry) -> str:
    if e.modality == "text" and e.contents:
        return str(e.contents[0]).strip().lower()
    # for non-text, approximate by joining contents
    return " ".join([str(x) for x in (e.contents or [])]).strip().lower()


def _users_intersect(a: Any, b: Any) -> bool:
    la = set([str(x) for x in (a or [])]) if isinstance(a, list) else set([str(a)]) if a else set()
    lb = set([str(x) for x in (b or [])]) if isinstance(b, list) else set([str(b)]) if b else set()
    return bool(la & lb)


def candidate_filter(existing: List[MemoryEntry], new: MemoryEntry) -> List[MemoryEntry]:
    mdn = new.metadata or {}
    out: List[MemoryEntry] = []
    for e in existing:
        mde = e.metadata or {}
        # 同域，且用户集合有交集；同 kind/modality
        if mde.get("memory_domain") != mdn.get("memory_domain"):
            continue
        if not _users_intersect(mde.get("user_id"), mdn.get("user_id")):
            continue
        if e.kind != new.kind or e.modality != new.modality:
            continue
        out.append(e)
    return out


def decide_against_one(existing: MemoryEntry, new: MemoryEntry, update_thresh: float = 0.85, reinforce_thresh: float = 0.6) -> MergeDecision:
    # Only text similarity for now; other modalities fallback to string join
    a = _norm_text(existing)
    b = _norm_text(new)
    score = difflib.SequenceMatcher(None, a, b).ratio() if a and b else 0.0
    if score >= update_thresh:
        return MergeDecision(action="UPDATE", score=score, reason="high textual similarity", target_id=existing.id)
    if score >= reinforce_thresh:
        return MergeDecision(action="REINFORCE", score=score, reason="near-duplicate evidence", target_id=existing.id)
    return MergeDecision(action="ADD", score=score, reason="low similarity; keep as new")


def decide(existing: List[MemoryEntry], new: MemoryEntry, update_thresh: float = 0.85, reinforce_thresh: float = 0.6) -> MergeDecision:
    cands = candidate_filter(existing, new)
    if not cands:
        return MergeDecision(action="ADD", score=0.0, reason="no candidate in same domain/user/modality")
    # choose best by similarity
    best: Tuple[Optional[MergeDecision], float] = (None, -1.0)
    for e in cands:
        d = decide_against_one(e, new, update_thresh=update_thresh, reinforce_thresh=reinforce_thresh)
        if d.score > best[1]:
            best = (d, d.score)
    return best[0] if best[0] is not None else MergeDecision(action="ADD", score=0.0, reason="no suitable candidate")
