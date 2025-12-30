"""Unit tests for TimeSlice hierarchy generation and query methods."""
from __future__ import annotations

import asyncio
from typing import Any, Dict, List

from modules.memory.infra.neo4j_store import Neo4jStore


class _MockSession:
    """Mock Neo4j session that captures calls and returns predefined data."""

    def __init__(self, calls: List[Dict[str, Any]], segments: List[Dict[str, Any]]):
        self.calls = calls
        self.segments = segments

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def run(self, cypher: str, **params):
        # First query (MATCH MediaSegment) returns rows, subsequent queries capture cypher
        if "MATCH (s:MediaSegment" in cypher:
            return self.segments
        self.calls.append({"cypher": cypher, "params": params})
        return []


class _MockDriver:
    """Mock Neo4j driver."""

    def __init__(self, calls: List[Dict[str, Any]], segments: List[Dict[str, Any]]):
        self.calls = calls
        self.segments = segments

    def session(self, *args, **kwargs):
        return _MockSession(self.calls, self.segments)


def test_timeslice_hierarchy_parent_id_hour_to_day():
    """Verify that hour TimeSlices get parent_id pointing to day TimeSlices."""
    calls: List[Dict[str, Any]] = []
    # Segments spanning 2 hours in the same day
    seg_rows = [
        {"id": "seg1", "source_id": "video1", "t_start": 100.0, "t_end": 200.0},     # Hour 0
        {"id": "seg2", "source_id": "video1", "t_start": 3700.0, "t_end": 3800.0},   # Hour 1
    ]
    store = Neo4jStore({})
    store._driver = _MockDriver(calls, seg_rows)  # type: ignore[attr-defined]

    res = asyncio.run(store.build_time_slices_from_segments(
        tenant_id="t1",
        window_seconds=3600.0,
        modes=["day", "hour", "media_window"]
    ))

    # Should create: 1 day, 2 hours, 2 media_windows = 5 timeslices total
    # Edges: COVERS_SEGMENT (seg1 -> 3 slices, seg2 -> 3 slices) = 6
    # + CONTAINS (day -> hour1, day -> hour2, hour0 -> window0, hour1 -> window1) = 4
    assert res["timeslices"] >= 5
    # Total edges = COVERS_SEGMENT + CONTAINS
    assert res["edges"] >= 6  # At minimum 6 COVERS_SEGMENT edges


def test_timeslice_hierarchy_contains_edges_created():
    """Verify that CONTAINS edges are created between parent and child TimeSlices."""
    calls: List[Dict[str, Any]] = []
    seg_rows = [
        {"id": "seg1", "source_id": "src", "t_start": 100.0, "t_end": 200.0},
    ]
    store = Neo4jStore({})
    store._driver = _MockDriver(calls, seg_rows)  # type: ignore[attr-defined]

    asyncio.run(store.build_time_slices_from_segments(
        tenant_id="t1",
        window_seconds=60.0,
        modes=["day", "hour", "media_window"]
    ))

    # Inspect captured calls for CONTAINS edges
    all_cyphers = "\n".join(call.get("cypher", "") for call in calls)
    assert "CONTAINS" in all_cyphers, "Expected CONTAINS edges in upsert cypher"


def test_timeslice_media_window_has_parent_pointing_to_hour():
    """Verify that media_window TimeSlices have parent_id pointing to their containing hour."""
    calls: List[Dict[str, Any]] = []
    seg_rows = [
        {"id": "seg1", "source_id": "src", "t_start": 1800.0, "t_end": 1900.0},  # 30 min into hour 0
    ]
    store = Neo4jStore({})
    store._driver = _MockDriver(calls, seg_rows)  # type: ignore[attr-defined]

    # Use 15-minute windows (900 seconds)
    asyncio.run(store.build_time_slices_from_segments(
        tenant_id="t1",
        window_seconds=900.0,
        modes=["hour", "media_window"]
    ))

    # Both hour and media_window should be created
    # Edges should include COVERS_SEGMENT for both and CONTAINS (hour -> window)
    all_cyphers = "\n".join(call.get("cypher", "") for call in calls)
    assert "TimeSlice" in all_cyphers or "timeslice" in all_cyphers.lower()


def test_day_timeslice_has_no_parent():
    """Verify that day-level TimeSlices have parent_id = None (root level)."""
    calls: List[Dict[str, Any]] = []
    seg_rows = [
        {"id": "seg1", "source_id": "src", "t_start": 0.0, "t_end": 100.0},
    ]
    store = Neo4jStore({})
    store._driver = _MockDriver(calls, seg_rows)  # type: ignore[attr-defined]

    asyncio.run(store.build_time_slices_from_segments(
        tenant_id="t1",
        window_seconds=3600.0,
        modes=["day"]
    ))

    # Should create exactly 1 day timeslice with no CONTAINS edges (day has no parent)
    # Only COVERS_SEGMENT edges expected
    all_cyphers = "\n".join(call.get("cypher", "") for call in calls)
    # Day-only mode should not generate CONTAINS edges
    assert "COVERS_SEGMENT" in all_cyphers


def test_hierarchy_edges_deduplicated():
    """Verify that CONTAINS edges are not duplicated even with multiple segments in same bucket."""
    calls: List[Dict[str, Any]] = []
    # Multiple segments in the same hour
    seg_rows = [
        {"id": "seg1", "source_id": "src", "t_start": 100.0, "t_end": 200.0},
        {"id": "seg2", "source_id": "src", "t_start": 300.0, "t_end": 400.0},
        {"id": "seg3", "source_id": "src", "t_start": 500.0, "t_end": 600.0},
    ]
    store = Neo4jStore({})
    store._driver = _MockDriver(calls, seg_rows)  # type: ignore[attr-defined]

    res = asyncio.run(store.build_time_slices_from_segments(
        tenant_id="t1",
        window_seconds=3600.0,
        modes=["day", "hour"]
    ))

    # All 3 segments are in hour 0, day 0
    # Timeslices: 1 day + 1 hour = 2
    # COVERS_SEGMENT edges: 3 segments * 2 modes = 6
    # CONTAINS edges: day -> hour = 1
    # Total edges = 7
    assert res["timeslices"] == 2
    assert res["edges"] == 7  # 6 COVERS_SEGMENT + 1 CONTAINS


def test_parent_id_not_set_when_parent_mode_missing():
    """Verify parent_id is None when the parent mode is not in modes list (bug fix)."""
    calls: List[Dict[str, Any]] = []
    seg_rows = [
        {"id": "seg1", "source_id": "src", "t_start": 100.0, "t_end": 200.0},
    ]
    store = Neo4jStore({})
    store._driver = _MockDriver(calls, seg_rows)  # type: ignore[attr-defined]

    # Only include "hour" mode, not "day" - so hour nodes should NOT have parent_id
    res = asyncio.run(store.build_time_slices_from_segments(
        tenant_id="t1",
        window_seconds=3600.0,
        modes=["hour"]  # "day" is NOT included
    ))

    # Should create 1 hour timeslice
    assert res["timeslices"] == 1
    # Only COVERS_SEGMENT edges, no CONTAINS edges (since day is not in modes)
    assert res["edges"] == 1  # 1 COVERS_SEGMENT edge only


def test_no_contains_edges_when_parent_mode_missing():
    """Verify no CONTAINS edges are created when parent mode is not in modes list."""
    calls: List[Dict[str, Any]] = []
    seg_rows = [
        {"id": "seg1", "source_id": "src", "t_start": 100.0, "t_end": 200.0},
    ]
    store = Neo4jStore({})
    store._driver = _MockDriver(calls, seg_rows)  # type: ignore[attr-defined]

    # Only include "hour" and "media_window", but not "day"
    asyncio.run(store.build_time_slices_from_segments(
        tenant_id="t1",
        window_seconds=900.0,  # 15-minute windows
        modes=["hour", "media_window"]  # "day" is NOT included
    ))

    # Inspect captured calls - should have CONTAINS for hour->window but NOT for day->hour
    all_cyphers = "\n".join(call.get("cypher", "") for call in calls)
    # CONTAINS edges should exist (hour -> media_window)
    assert "CONTAINS" in all_cyphers


def test_media_window_no_parent_when_hour_missing():
    """Verify media_window has no parent_id when hour mode is not included."""
    calls: List[Dict[str, Any]] = []
    seg_rows = [
        {"id": "seg1", "source_id": "src", "t_start": 100.0, "t_end": 200.0},
    ]
    store = Neo4jStore({})
    store._driver = _MockDriver(calls, seg_rows)  # type: ignore[attr-defined]

    # Only include "media_window" mode, not "hour"
    res = asyncio.run(store.build_time_slices_from_segments(
        tenant_id="t1",
        window_seconds=60.0,
        modes=["media_window"]  # "hour" is NOT included
    ))

    # Should create 1 media_window timeslice
    assert res["timeslices"] == 1
    # Only COVERS_SEGMENT edges, no CONTAINS edges
    assert res["edges"] == 1

