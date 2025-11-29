from __future__ import annotations

import asyncio
from typing import Any, Dict, List

from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.application.graph_service import GraphService, GraphValidationError
from modules.memory.contracts.graph_models import (
    MediaSegment,
    Evidence,
    Entity,
    GraphEdge,
    GraphUpsertRequest,
    TimeSlice,
)


class _Tx:
    def __init__(self, calls: List[Dict[str, Any]]):
        self.calls = calls

    def run(self, cypher: str, **params):
        self.calls.append({"cypher": cypher, "params": params})
        return []


class _Sess:
    def __init__(self, calls: List[Dict[str, Any]]):
        self.calls = calls

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False

    def run(self, cypher: str, **params):
        self.calls.append({"cypher": cypher, "params": params})
        return []


class _Driver:
    def __init__(self, calls: List[Dict[str, Any]]):
        self.calls = calls

    def session(self, *args, **kwargs):
        return _Sess(self.calls)


def test_graph_service_rejects_mixed_tenant():
    svc = GraphService(Neo4jStore({}))
    req = GraphUpsertRequest(
        segments=[MediaSegment(id="s1", tenant_id="a", source_id="src", t_media_start=0.0, t_media_end=1.0)],
        evidences=[Evidence(id="e1", tenant_id="b", source_id="src", algorithm="a", algorithm_version="1", confidence=0.9)],
    )
    try:
        asyncio.run(svc.upsert(req))
    except GraphValidationError:
        return
    assert False, "expected GraphValidationError for mixed tenant_id"


def test_upsert_graph_v0_merges_nodes_and_edges():
    calls: List[Dict[str, Any]] = []
    store = Neo4jStore({})
    store._driver = _Driver(calls)  # type: ignore[attr-defined]

    seg = MediaSegment(
        id="s1",
        tenant_id="t",
        source_id="src",
        t_media_start=0.0,
        t_media_end=1.0,
        has_physical_time=False,
        time_origin="media",
    )
    ent = Entity(id="en1", tenant_id="t", type="PERSON")
    ev = Evidence(id="ev1", tenant_id="t", source_id="src", algorithm="algo", algorithm_version="1", confidence=0.8)
    edge = GraphEdge(src_id="s1", dst_id="ev1", rel_type="CONTAINS_EVIDENCE", tenant_id="t")

    asyncio.run(
        store.upsert_graph_v0(
            segments=[seg],
            evidences=[ev],
            entities=[ent],
            events=[],
            places=[],
            edges=[edge],
        )
    )

    # Expect MERGE statements for nodes and edges
    cyphers = "\n".join(c["cypher"] for c in calls)
    assert "MediaSegment" in cyphers
    assert "Evidence" in cyphers
    assert "CONTAINS_EVIDENCE" in cyphers


def test_upsert_graph_v0_with_timeslice_and_v02_edges():
    calls: List[Dict[str, Any]] = []
    store = Neo4jStore({})
    store._driver = _Driver(calls)  # type: ignore[attr-defined]

    ts = GraphUpsertRequest(
        segments=[],
        evidences=[],
        entities=[],
        events=[],
        places=[],
        time_slices=[
            TimeSlice(
                id="ts1",
                tenant_id="t",
                kind="physical",
                t_abs_start=None,
                t_abs_end=None,
                t_media_start=0.0,
                t_media_end=10.0,
            )
        ],
        edges=[
            GraphEdge(
                src_id="ts1",
                dst_id="e1",
                rel_type="COVERS_EVENT",
                tenant_id="t",
                src_type="TimeSlice",
                dst_type="Event",
            ),
            GraphEdge(
                src_id="ev_a",
                dst_id="ev_b",
                rel_type="NEXT_EVENT",
                tenant_id="t",
            ),
            GraphEdge(
                src_id="ent_a",
                dst_id="ent_b",
                rel_type="CO_OCCURS_WITH",
                tenant_id="t",
            ),
            GraphEdge(
                src_id="ev_a",
                dst_id="ev_b",
                rel_type="CAUSES",
                tenant_id="t",
                status="candidate",
                layer="hypothesis",
            ),
        ],
    )

    asyncio.run(
        store.upsert_graph_v0(
            segments=[],
            evidences=[],
            entities=[],
            events=[],
            places=[],
            time_slices=ts.time_slices,
            edges=ts.edges,
        )
    )

    cyphers = "\n".join(c["cypher"] for c in calls)
    assert "TimeSlice" in cyphers
    assert "COVERS_EVENT" in cyphers
    assert "NEXT_EVENT" in cyphers
    assert "CO_OCCURS_WITH" in cyphers
    assert "CAUSES" in cyphers
