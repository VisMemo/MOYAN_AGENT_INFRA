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

    async def graph_upsert_v0(self, req: GraphUpsertRequest, *, tenant_id: str | None = None) -> None:
        """Async upsert graph data to memory service."""
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/upsert"
        async with httpx.AsyncClient(timeout=self.timeout, trust_env=False) as client:
            resp = await client.post(
                url,
                json=req.model_dump(mode="json"),
                headers={"X-Tenant-ID": tid, "Content-Type": "application/json"},
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Graph upsert failed: {resp.status_code} {resp.text}")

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


__all__ = ["GraphApiClient"]
