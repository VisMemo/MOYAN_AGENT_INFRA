from __future__ import annotations

"""MemoryPort protocol (stable contract)."""

from typing import Protocol, List, Optional
from memory.contracts.memory_models import (
    MemoryEntry,
    Edge,
    SearchFilters,
    SearchResult,
)


class MemoryPort(Protocol):
    async def search(
        self,
        query: str,
        *,
        topk: int = 10,
        filters: Optional[SearchFilters] = None,
        expand_graph: bool = True,
        threshold: Optional[float] = None,
    ) -> SearchResult:
        ...

    async def write(self, entries: List[MemoryEntry], links: Optional[List[Edge]] = None, *, upsert: bool = True) -> str:
        ...

    async def update(self, entries: List[MemoryEntry]) -> str:
        ...

    async def delete(self, entry_ids: List[str]) -> str:
        ...

    async def link(self, edges: List[Edge]) -> str:
        ...

    # Optional convenience methods (Phase 2)
    # async def write_with_version(self, entries: List[MemoryEntry]) -> Version: ...
