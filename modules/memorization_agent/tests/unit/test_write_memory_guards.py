from __future__ import annotations

import pytest

from modules.memorization_agent.application import metrics
from modules.memorization_agent.application.write_guard import guard_entries_edges
from modules.memory.contracts.memory_models import MemoryEntry, Edge


def _entry(md: dict) -> MemoryEntry:
    return MemoryEntry(kind="semantic", modality="text", contents=["t"], metadata=md)


def test_guard_raises_when_three_keys_missing():
    entries = [_entry({})]
    edges: list[Edge] = []
    with pytest.raises(ValueError):
        guard_entries_edges(entries, edges, {})


def test_guard_raises_on_invalid_relation():
    metrics.reset_metrics()
    defaults = {"user_id": ["u"], "memory_domain": "d", "run_id": "r"}
    entries = [_entry(defaults)]
    bad_edge = Edge(src_id="a", dst_id="b", rel_type="invalid_rel")
    with pytest.raises(ValueError):
        guard_entries_edges(entries, [bad_edge], defaults)
    assert metrics.counter_value(
        "memorization_guard_rejections_total", labels={"reason": "rel_not_whitelisted"}
    ) >= 1.0


def test_guard_passes_on_valid_entries_edges():
    metrics.reset_metrics()
    defaults = {"user_id": ["u"], "memory_domain": "d", "run_id": "r"}
    entries = [_entry(defaults)]
    ok_edge = Edge(src_id="a", dst_id="b", rel_type="appears_in")
    ok_edge2 = Edge(src_id="b", dst_id="c", rel_type="after")
    ok_edge3 = Edge(src_id="c", dst_id="d", rel_type="occurs_at")
    guard_entries_edges(entries, [ok_edge, ok_edge2, ok_edge3], defaults)  # should not raise
    assert metrics.counter_value(
        "memorization_guard_writes_total", labels={"status": "accepted"}
    ) == 1.0
    assert metrics.counter_value(
        "memorization_guard_relation_total", labels={"rel": "appears_in"}
    ) == 1.0
    assert metrics.counter_value(
        "memorization_guard_relation_total", labels={"rel": "after"}
    ) == 1.0
    assert metrics.counter_value(
        "memorization_guard_relation_total", labels={"rel": "occurs_at"}
    ) == 1.0
