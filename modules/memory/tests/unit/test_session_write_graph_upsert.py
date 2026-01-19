from __future__ import annotations

import asyncio
from typing import Any, Dict, List, Optional

from modules.memory.application.service import MemoryService
from modules.memory.contracts.graph_models import GraphUpsertRequest
from modules.memory.infra.audit_store import AuditStore
from modules.memory.infra.inmem_graph_store import InMemGraphStore
from modules.memory.infra.inmem_vector_store import InMemVectorStore
from modules.memory.session_write import session_write


class _CapturingStore:
    def __init__(self, svc: MemoryService, *, fail_graph: bool = False) -> None:
        self._svc = svc
        self.fail_graph = bool(fail_graph)
        self.graph_reqs: List[GraphUpsertRequest] = []

    async def search(self, *args, **kwargs):
        return await self._svc.search(*args, **kwargs)

    async def write(self, *args, **kwargs):
        return await self._svc.write(*args, **kwargs)

    async def delete(self, *args, **kwargs):
        return await self._svc.delete(*args, **kwargs)

    async def graph_upsert_v0(self, body: GraphUpsertRequest) -> None:
        if self.fail_graph:
            raise RuntimeError("neo4j_timeout")
        self.graph_reqs.append(body)

    async def publish_entries(self, *args, **kwargs):
        return await self._svc.publish_entries(*args, **kwargs)


def test_session_write_graph_upsert_best_effort_calls_graph_upsert() -> None:
    async def _run() -> None:
        vec = InMemVectorStore()
        graph = InMemGraphStore()
        audit = AuditStore()
        svc = MemoryService(vec, graph, audit)
        store = _CapturingStore(svc)

        turns = [
            {"dia_id": "D1:1", "speaker": "User", "text": "I like sci-fi movies.", "timestamp_iso": "2025-01-01T00:00:00+00:00"},
            {"dia_id": "D1:2", "speaker": "Assistant", "text": "Got it.", "timestamp_iso": "2025-01-01T00:01:00+00:00"},
        ]

        r = await session_write(
            store,
            tenant_id="t",
            user_tokens=["u:alice"],
            session_id="sess-g1",
            turns=turns,
            extract=False,
            graph_policy="best_effort",
        )
        assert r["status"] == "ok"
        assert r["trace"]["graph_upsert_status"] == "ok"
        assert len(store.graph_reqs) == 1
        req = store.graph_reqs[0]
        assert len(req.events) == 0
        assert len(req.utterances) >= 1
        assert any(e.rel_type == "CONTAINS_EVIDENCE" for e in req.edges)

    asyncio.run(_run())


def test_session_write_graph_upsert_require_fails_when_graph_fails() -> None:
    async def _run() -> None:
        vec = InMemVectorStore()
        graph = InMemGraphStore()
        audit = AuditStore()
        svc = MemoryService(vec, graph, audit)
        store = _CapturingStore(svc, fail_graph=True)

        turns = [
            {"dia_id": "D1:1", "speaker": "User", "text": "I like sci-fi movies.", "timestamp_iso": "2025-01-01T00:00:00+00:00"},
            {"dia_id": "D1:2", "speaker": "Assistant", "text": "Got it.", "timestamp_iso": "2025-01-01T00:01:00+00:00"},
        ]

        r = await session_write(
            store,
            tenant_id="t",
            user_tokens=["u:alice"],
            session_id="sess-g2",
            turns=turns,
            extract=False,
            graph_policy="require",
        )
        assert r["status"] == "failed"

        # marker should be written as failed (retryable).
        marker = next(e for e in vec.dump().values() if str(e.metadata.get("node_type") or "") == "session_marker")
        assert str(marker.metadata.get("status")) == "failed"

    asyncio.run(_run())


def test_session_write_can_disable_default_graph_upsert() -> None:
    async def _run() -> None:
        vec = InMemVectorStore()
        graph = InMemGraphStore()
        audit = AuditStore()
        svc = MemoryService(vec, graph, audit)
        store = _CapturingStore(svc)

        turns = [{"dia_id": "D1:1", "speaker": "User", "text": "Hello"}]
        r = await session_write(
            store,
            tenant_id="t",
            user_tokens=["u:alice"],
            session_id="sess-g3",
            turns=turns,
            extract=False,
            graph_upsert=False,
        )
        assert r["status"] == "ok"
        assert r["trace"]["graph_upsert_status"] == "skipped"
        assert store.graph_reqs == []
        # When graph_upsert is disabled, no TKG vector index entries should be written either.
        assert not any(
            (e.metadata.get("source") == "tkg_dialog_utterance_index_v1")
            for e in vec.dump().values()
        )

    asyncio.run(_run())
