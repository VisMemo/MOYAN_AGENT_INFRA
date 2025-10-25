from __future__ import annotations

from typing import Protocol, List, Optional
from modules.memory.contracts.memory_models import (
    MemoryEntry,
    Edge,
    SearchFilters,
    SearchResult,
    Version,
)


class MemoryPort(Protocol):
    """Unified memory store (Qdrant + Neo4j) public interface.

    All sources (m3/mem0/ctrl) should go through this Port. Implementation lives in application/service.py
    with concrete infra stores injected (qdrant_store, neo4j_store, audit_store).
    """

    async def search(
        self,
        query: str,
        *,
        topk: int = 10,
        filters: Optional[SearchFilters] = None,
        expand_graph: bool = True,
        threshold: Optional[float] = None,
        scope: Optional[str] = None,
    ) -> SearchResult:
        """ANN → graph neighborhood expansion → re-rank → hints."""

    async def write(
        self,
        entries: List[MemoryEntry],
        links: Optional[List[Edge]] = None,
        *,
        upsert: bool = True,
    ) -> Version:
        """Batch write (vectors + graph relations). Returns a version/batch id."""

    async def update(self, memory_id: str, patch: dict, *, reason: Optional[str] = None) -> Version:
        """Update contents/metadata (importance/ttl/pinned/...). Returns new version."""

    async def delete(self, memory_id: str, *, soft: bool = True, reason: Optional[str] = None) -> Version:
        """Soft delete by default (with audit). Returns version."""

    async def link(self, src_id: str, dst_id: str, rel_type: str, *, weight: Optional[float] = None) -> bool:
        """Create/update/delete relations in Neo4j (MERGE/DELETE)."""
