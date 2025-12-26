from __future__ import annotations

import httpx
import os
from modules.memory.contracts.graph_models import GraphUpsertRequest


class GraphApiClient:
    """Minimal client to call Memory Graph v0.1 HTTP endpoints."""

    def __init__(self, api_base: str, tenant_id: str, *, timeout: float = 10.0):
        self.api_base = api_base.rstrip("/")
        self.tenant_id = tenant_id
        self.timeout = float(timeout)
        self.admin_token = os.getenv("MEMA_MEMORY_ADMIN_TOKEN")  # optional
        self.token = os.getenv("MEMA_MEMORY_TOKEN")  # optional (non-admin)

    async def graph_upsert_v0(self, req: GraphUpsertRequest, *, tenant_id: str | None = None) -> None:
        """Async upsert graph data to memory service."""
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/upsert"
        headers = {"X-Tenant-ID": tid, "Content-Type": "application/json"}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.post(
                url,
                json=req.model_dump(mode="json"),
                headers=headers,
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Graph upsert failed: {resp.status_code} {resp.text}")

    async def segments(
        self,
        *,
        tenant_id: str | None = None,
        source_id: str | None = None,
        start: float | None = None,
        end: float | None = None,
        modality: str | None = None,
        limit: int = 100,
    ):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/segments"
        params: dict[str, object] = {"limit": int(limit)}
        if source_id is not None:
            params["source_id"] = source_id
        if start is not None:
            params["start"] = float(start)
        if end is not None:
            params["end"] = float(end)
        if modality is not None:
            params["modality"] = modality
        headers = {"X-Tenant-ID": tid}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.get(url, params=params, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"segments failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def entity_timeline(self, *, tenant_id: str | None = None, entity_id: str, limit: int = 200):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/entities/{entity_id}/timeline"
        headers = {"X-Tenant-ID": tid}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.get(url, params={"limit": int(limit)}, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"entity_timeline failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def events(
        self,
        *,
        tenant_id: str | None = None,
        segment_id: str | None = None,
        entity_id: str | None = None,
        place_id: str | None = None,
        source_id: str | None = None,
        relation: str | None = None,
        layer: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/events"
        params: dict[str, object] = {"limit": int(limit)}
        if segment_id is not None:
            params["segment_id"] = segment_id
        if entity_id is not None:
            params["entity_id"] = entity_id
        if place_id is not None:
            params["place_id"] = place_id
        if source_id is not None:
            params["source_id"] = source_id
        if relation is not None:
            params["relation"] = relation
        if layer is not None:
            params["layer"] = layer
        if status is not None:
            params["status"] = status
        headers = {"X-Tenant-ID": tid}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.get(url, params=params, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"events failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def event_detail(self, *, tenant_id: str | None = None, event_id: str):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/events/{event_id}"
        headers = {"X-Tenant-ID": tid}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"event_detail failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def places(
        self,
        *,
        tenant_id: str | None = None,
        name: str | None = None,
        segment_id: str | None = None,
        covers_timeslice: str | None = None,
        limit: int = 100,
    ):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/places"
        params: dict[str, object] = {"limit": int(limit)}
        if name is not None:
            params["name"] = name
        if segment_id is not None:
            params["segment_id"] = segment_id
        if covers_timeslice is not None:
            params["covers_timeslice"] = covers_timeslice
        headers = {"X-Tenant-ID": tid}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.get(url, params=params, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"places failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def place_detail(self, *, tenant_id: str | None = None, place_id: str):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/places/{place_id}"
        headers = {"X-Tenant-ID": tid}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.get(url, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"place_detail failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def timeslices(self, *, tenant_id: str | None = None, kind: str | None = None, covers_segment: str | None = None, covers_event: str | None = None, limit: int = 100):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/timeslices"
        params: dict[str, object] = {"limit": int(limit)}
        if kind is not None:
            params["kind"] = kind
        if covers_segment is not None:
            params["covers_segment"] = covers_segment
        if covers_event is not None:
            params["covers_event"] = covers_event
        headers = {"X-Tenant-ID": tid}
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.get(url, params=params, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"timeslices failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def equiv_pending_list(self, *, tenant_id: str | None = None, status: str = "pending", limit: int = 200):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/admin/equiv/pending"
        headers = {"X-Tenant-ID": tid}
        if self.admin_token:
            headers["Authorization"] = f"Bearer {self.admin_token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.get(url, params={"status": status, "limit": int(limit)}, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"equiv_pending_list failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def equiv_approve(self, *, tenant_id: str | None = None, pending_id: str):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/admin/equiv/approve"
        headers = {"X-Tenant-ID": tid, "Content-Type": "application/json"}
        if self.admin_token:
            headers["Authorization"] = f"Bearer {self.admin_token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.post(url, json={"id": pending_id}, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"equiv_approve failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def equiv_reject(self, *, tenant_id: str | None = None, pending_id: str):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/admin/equiv/reject"
        headers = {"X-Tenant-ID": tid, "Content-Type": "application/json"}
        if self.admin_token:
            headers["Authorization"] = f"Bearer {self.admin_token}"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.post(url, json={"id": pending_id}, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"equiv_reject failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def build_event_relations(
        self,
        *,
        tenant_id: str | None = None,
        source_id: str | None = None,
        place_id: str | None = None,
        limit: int = 1000,
        create_causes: bool = True,
    ):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/admin/build_event_relations"
        headers = {"X-Tenant-ID": tid, "Content-Type": "application/json"}
        token = self.admin_token or self.token
        if token:
            headers["Authorization"] = f"Bearer {token}"
        payload = {
            "source_id": source_id,
            "place_id": place_id,
            "limit": int(limit),
            "create_causes": bool(create_causes),
        }
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"build_event_relations failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def build_time_slices(
        self,
        *,
        tenant_id: str | None = None,
        window_seconds: float = 3600.0,
        source_id: str | None = None,
        modality: str | None = None,
        modes: list[str] | None = None,
    ):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/admin/build_timeslices"
        headers = {"X-Tenant-ID": tid, "Content-Type": "application/json"}
        token = self.admin_token or self.token
        if token:
            headers["Authorization"] = f"Bearer {token}"
        payload = {
            "window_seconds": float(window_seconds),
            "source_id": source_id,
            "modality": modality,
            "modes": modes,
        }
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"build_time_slices failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def build_cooccurs(self, *, tenant_id: str | None = None, min_weight: float = 1.0):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/admin/build_cooccurs"
        headers = {"X-Tenant-ID": tid, "Content-Type": "application/json"}
        token = self.admin_token or self.token
        if token:
            headers["Authorization"] = f"Bearer {token}"
        payload = {"min_weight": float(min_weight)}
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"build_cooccurs failed: {resp.status_code} {resp.text}")
            return resp.json()

    async def build_first_meetings(self, *, tenant_id: str | None = None, limit: int = 5000):
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/admin/build_first_meetings"
        headers = {"X-Tenant-ID": tid, "Content-Type": "application/json"}
        token = self.admin_token or self.token
        if token:
            headers["Authorization"] = f"Bearer {token}"
        payload = {"limit": int(limit)}
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.post(url, json=payload, headers=headers)
            if resp.status_code != 200:
                raise RuntimeError(f"build_first_meetings failed: {resp.status_code} {resp.text}")
            return resp.json()


__all__ = ["GraphApiClient"]
