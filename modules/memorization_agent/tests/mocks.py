from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Dict, List, Mapping, Optional

from modules.memory.application.service import MemoryService
from modules.memory.contracts.memory_models import Edge, MemoryEntry, Version


@dataclass(frozen=True, slots=True)
class WriteCall:
    entries: List[MemoryEntry]
    edges: List[Edge]


@dataclass(frozen=True, slots=True)
class LinkCall:
    src_id: str
    dst_id: str
    rel_type: str
    weight: float | None
    confirm: bool | None


@dataclass(frozen=True, slots=True)
class UpdateCall:
    memory_id: str
    patch: Dict[str, Any]
    reason: str | None
    confirm: bool | None


@dataclass(frozen=True, slots=True)
class RollbackCall:
    version: str


class MockMemoryAdapter:
    """
    Centralized, contract-aligned test double for `ctx["memory_adapter"]`.

    This is NOT a "smart fake". It exists to:
    - match the current production adapter interface surface
    - record calls for assertions
    - provide stable, boring return shapes used by pipeline code
    """

    def __init__(
        self,
        *,
        write_version: str = "v",
        link_ok: bool = True,
        update_ok: bool = True,
        update_version: str = "v2",
        rollback_ok: bool = True,
    ) -> None:
        self.write_version = str(write_version)
        self.link_ok = bool(link_ok)
        self.update_ok = bool(update_ok)
        self.update_version = str(update_version)
        self.rollback_ok = bool(rollback_ok)

        self.routing_headers: Dict[str, str] = {}

        self.write_calls: List[WriteCall] = []
        self.link_calls: List[LinkCall] = []
        self.update_calls: List[UpdateCall] = []
        self.rollback_calls: List[RollbackCall] = []

        # Convenience mirrors for legacy per-test adapters (keep names stable to reduce churn).
        self.entries: List[MemoryEntry] = []
        self.edges: List[Edge] = []
        self.written_entries: List[MemoryEntry] = []
        self.written_edges: List[Edge] = []
        self.written_entries_dump: List[Dict[str, Any]] = []
        self.written_edges_dump: List[Dict[str, Any]] = []
        self.updates: List[Dict[str, Any]] = []

    def set_routing_headers(self, headers: Mapping[str, str] | None) -> None:
        self.routing_headers = {str(k): str(v) for k, v in (headers or {}).items() if v}

    async def write(self, entries: List[MemoryEntry], edges: List[Edge]) -> Dict[str, Any]:
        self.entries = list(entries)
        self.edges = list(edges)
        self.written_entries = list(entries)
        self.written_edges = list(edges)
        self.written_entries_dump = [e.model_dump() for e in entries]
        self.written_edges_dump = [ed.model_dump() for ed in edges]
        self.write_calls.append(WriteCall(entries=list(entries), edges=list(edges)))
        return {"version": self.write_version, "count": len(entries)}

    async def link(
        self,
        src_id: str,
        dst_id: str,
        rel_type: str,
        *,
        weight: float | None = None,
        confirm: bool | None = None,
    ) -> Dict[str, Any]:
        self.link_calls.append(
            LinkCall(
                src_id=str(src_id),
                dst_id=str(dst_id),
                rel_type=str(rel_type),
                weight=weight if weight is None else float(weight),
                confirm=confirm if confirm is None else bool(confirm),
            )
        )
        return {"ok": self.link_ok}

    async def update(
        self,
        memory_id: str,
        patch: Dict[str, Any],
        *,
        reason: str | None = None,
        confirm: bool | None = None,
    ) -> Dict[str, Any]:
        call = UpdateCall(
            memory_id=str(memory_id),
            patch=dict(patch or {}),
            reason=reason,
            confirm=confirm,
        )
        self.update_calls.append(call)
        self.updates.append({"id": call.memory_id, "patch": call.patch, "reason": call.reason, "confirm": call.confirm})
        return {"ok": self.update_ok, "version": self.update_version}

    async def rollback_version(self, version: str) -> Dict[str, Any]:
        self.rollback_calls.append(RollbackCall(version=str(version)))
        return {"ok": self.rollback_ok}


class _VectorStoreStub:
    def __init__(self) -> None:
        self.by_id: Dict[str, MemoryEntry] = {}
        self.upserts: List[List[MemoryEntry]] = []

    async def ensure_collections(self) -> None:
        return None

    async def upsert_vectors(self, entries: List[MemoryEntry]) -> None:
        self.upserts.append(list(entries))
        for e in entries:
            if e.id:
                self.by_id[str(e.id)] = e

    async def search_vectors(self, query: str, filters: Dict[str, Any], topk: int, threshold: Any) -> list[Any]:  # type: ignore[override]
        return []

    async def get(self, memory_id: str) -> MemoryEntry | None:
        return self.by_id.get(str(memory_id))

    async def delete_ids(self, ids: List[str]) -> None:
        for mid in ids:
            self.by_id.pop(str(mid), None)

    async def health(self) -> dict:
        return {"ok": True, "stub": True}


class _GraphStoreStub:
    def __init__(self) -> None:
        self.merge_nodes_calls: List[List[MemoryEntry]] = []
        self.merge_edges_calls: List[List[Edge]] = []
        self.merge_rel_calls: List[Dict[str, Any]] = []

    async def merge_nodes_edges(self, entries: List[MemoryEntry], links: Optional[List[Edge]] = None) -> None:
        self.merge_nodes_calls.append(list(entries))
        self.merge_edges_calls.append(list(links or []))

    async def merge_nodes_edges_batch(self, entries: List[MemoryEntry], links: Optional[List[Edge]] = None) -> None:
        await self.merge_nodes_edges(entries, links)

    async def merge_rel(self, src_id: str, dst_id: str, rel_type: str, *, weight: Optional[float] = None) -> None:
        self.merge_rel_calls.append({"src": src_id, "dst": dst_id, "rel_type": rel_type, "weight": weight})

    async def merge_rel_batch(self, links: List[Edge]) -> None:
        for ed in links:
            await self.merge_rel(ed.src_id, ed.dst_id, ed.rel_type, weight=ed.weight)

    async def delete_node(self, memory_id: str) -> None:
        return None

    async def expand_neighbors(self, *args: Any, **kwargs: Any) -> Any:  # pragma: no cover - not needed yet
        return {"neighbors": {}}

    async def touch(self, *args: Any, **kwargs: Any) -> None:  # pragma: no cover - not needed yet
        return None

    async def health(self) -> dict:
        return {"ok": True, "stub": True}


class _AuditNoop:
    def __init__(self) -> None:
        self.events: List[Dict[str, Any]] = []
        self._n = 0

    async def add_batch(self, event: str, entries: List[Any]) -> str:
        self._n += 1
        v = f"stub-batch-{event}-{self._n}"
        self.events.append({"version": v, "event": event, "obj_id": None, "payload": {"entries": entries}, "reason": None})
        return v

    async def add_one(self, event: str, obj_id: str, payload: Dict[str, Any], *, reason: Optional[str] = None) -> str:
        self._n += 1
        v = f"stub-{self._n}"
        self.events.append({"version": v, "event": event, "obj_id": obj_id, "payload": payload, "reason": reason})
        return v

    def get_event(self, version: str) -> Dict[str, Any] | None:  # pragma: no cover - only for rollback tests
        for e in self.events:
            if e.get("version") == version:
                return e
        return None


class InProcessMemoryAdapter:
    """
    Integration-grade adapter: runs real `MemoryService` logic in-process, with stub infra.

    This avoids external dependencies (Qdrant/Neo4j) while still exercising:
    - MemoryService.write governance normalization and id replacement
    - update/link safety behavior
    - the memorization_agent pipeline's adapter call patterns
    """

    def __init__(self, *, svc: MemoryService | None = None) -> None:
        self.vector_store = _VectorStoreStub()
        self.graph_store = _GraphStoreStub()
        self.audit_store = _AuditNoop()
        self.svc = svc or MemoryService(self.vector_store, self.graph_store, self.audit_store)
        self.routing_headers: Dict[str, str] = {}
        self.write_calls: List[WriteCall] = []
        self.link_calls: List[LinkCall] = []
        self.update_calls: List[UpdateCall] = []
        self.rollback_calls: List[RollbackCall] = []

    def set_routing_headers(self, headers: Mapping[str, str] | None) -> None:
        self.routing_headers = {str(k): str(v) for k, v in (headers or {}).items() if v}

    async def write(self, entries: List[MemoryEntry], edges: List[Edge]) -> Dict[str, Any]:
        self.write_calls.append(WriteCall(entries=list(entries), edges=list(edges)))
        ver = await self.svc.write(list(entries), list(edges))
        if isinstance(ver, tuple):
            ver_obj = ver[0]
        else:
            ver_obj = ver
        if not isinstance(ver_obj, Version):
            raise TypeError(f"expected Version, got {type(ver_obj)}")
        return {"version": ver_obj.value, "count": len(entries)}

    async def link(
        self,
        src_id: str,
        dst_id: str,
        rel_type: str,
        *,
        weight: float | None = None,
        confirm: bool | None = None,
    ) -> Dict[str, Any]:
        self.link_calls.append(
            LinkCall(
                src_id=str(src_id),
                dst_id=str(dst_id),
                rel_type=str(rel_type),
                weight=weight if weight is None else float(weight),
                confirm=confirm if confirm is None else bool(confirm),
            )
        )
        try:
            ok = await self.svc.link(src_id, dst_id, rel_type, weight=weight, confirm=confirm)
            return {"ok": bool(ok)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def update(
        self,
        memory_id: str,
        patch: Dict[str, Any],
        *,
        reason: str | None = None,
        confirm: bool | None = None,
    ) -> Dict[str, Any]:
        self.update_calls.append(
            UpdateCall(
                memory_id=str(memory_id),
                patch=dict(patch or {}),
                reason=reason,
                confirm=confirm,
            )
        )
        try:
            ver = await self.svc.update(memory_id, dict(patch or {}), reason=reason, confirm=confirm)
            if not isinstance(ver, Version):
                raise TypeError(f"expected Version, got {type(ver)}")
            return {"ok": True, "version": ver.value}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}

    async def rollback_version(self, version: str) -> Dict[str, Any]:
        self.rollback_calls.append(RollbackCall(version=str(version)))
        try:
            ok = await self.svc.rollback_version(str(version))
            return {"ok": bool(ok)}
        except Exception as exc:
            return {"ok": False, "error": str(exc)}
