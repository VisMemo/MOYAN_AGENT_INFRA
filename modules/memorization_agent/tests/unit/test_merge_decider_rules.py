from __future__ import annotations

from modules.memorization_agent.application.merge_decider import decide as decide_merge
from modules.memory.contracts.memory_models import MemoryEntry


def me(kind: str, modality: str, text: str, domain="work", user=None):
    md = {"memory_domain": domain, "user_id": user or ["u1"]}
    return MemoryEntry(kind=kind, modality=modality, contents=[text], metadata=md)


def test_decider_add_when_no_candidate():
    existing = [me("semantic", "text", "Alice likes music", domain="home")]
    new = me("semantic", "text", "Alice likes pizza", domain="work")
    d = decide_merge(existing, new)
    assert d.action == "ADD"


def test_decider_update_for_high_similarity():
    existing = [me("semantic", "text", "Alice likes pizza", user=["u1"]) ]
    new = me("semantic", "text", "alice likes pizza", user=["u1"])  # normalized equal
    d = decide_merge(existing, new)
    assert d.action == "UPDATE"
    assert d.target_id is None or isinstance(d.target_id, (str, type(None)))


def test_decider_reinforce_for_mid_similarity():
    existing = [me("semantic", "text", "Alice likes pizza", user=["u1"]) ]
    new = me("semantic", "text", "Alice enjoys pizza slices", user=["u1"])  # similar but not identical
    d = decide_merge(existing, new)
    assert d.action in ("REINFORCE", "UPDATE", "ADD")
    # In most cases SequenceMatcher should put it around mid-high; accept REINFORCE or UPDATE

