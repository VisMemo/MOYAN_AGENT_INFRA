from __future__ import annotations

import asyncio
from typing import Any, Dict

from modules.memorization_agent.adapters.memory_adapter import MemoryAdapter
from modules.event_bus import bus as event_bus


def _make_inmem_service():
    """Build an in-memory MemoryService (no external deps)."""
    from modules.memory.application.service import MemoryService
    from modules.memory.infra.inmem_vector_store import InMemVectorStore
    from modules.memory.infra.inmem_graph_store import InMemGraphStore
    from modules.memory.infra.audit_store import AuditStore

    svc = MemoryService(InMemVectorStore(), InMemGraphStore(), AuditStore())
    # wire event publisher so memory_ready will be emitted
    svc.set_event_publisher(event_bus.publish)
    return svc


def test_e2e_write_publishes_memory_ready(monkeypatch):
    captured: list[Dict[str, Any]] = []
    event_bus.clear("memory_ready")
    event_bus.subscribe("memory_ready", lambda payload: captured.append(payload))

    # Patch create_service used by MemoryAdapter(local) to avoid external services
    from modules.memory.api import server as mem_server

    # monkeypatch the factory to return an in-mem service (sync)
    monkeypatch.setattr(mem_server, "create_service", lambda: _make_inmem_service())

    async def _run():
        adapter = MemoryAdapter(mode="local")
        entries = []
        # minimal semantic entry
        from modules.memory.contracts.memory_models import MemoryEntry

        entries.append(
            MemoryEntry(
                kind="semantic",
                modality="text",
                contents=["我 喜欢 科幻 电影"],
                metadata={
                    "source": "test",
                    "user_id": ["u-test"],
                    "memory_domain": "demo",
                    "run_id": "r-test",
                },
            )
        )
        res = await adapter.write(entries, edges=[])
        assert isinstance(res, dict) and "version" in res
        # event should be captured once
        assert len(captured) == 1
        assert captured[0].get("count", 0) >= 1

    asyncio.run(_run())
