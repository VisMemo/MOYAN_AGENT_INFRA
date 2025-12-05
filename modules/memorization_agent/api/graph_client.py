from __future__ import annotations

import httpx
from modules.memory.contracts.graph_models import GraphUpsertRequest


class GraphApiClient:
    """Minimal client to call Memory Graph v0.1 HTTP endpoints."""

    def __init__(self, api_base: str, tenant_id: str, *, timeout: float = 10.0):
        self.api_base = api_base.rstrip("/")
        self.tenant_id = tenant_id
        self.timeout = float(timeout)

    async def graph_upsert_v0(self, req: GraphUpsertRequest, *, tenant_id: str | None = None) -> None:
        """Async upsert graph data to memory service."""
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/upsert"
        async with httpx.AsyncClient(timeout=self.timeout) as client:
            resp = await client.post(
                url,
                json=req.model_dump(mode="json"),
                headers={"X-Tenant-ID": tid, "Content-Type": "application/json"},
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Graph upsert failed: {resp.status_code} {resp.text}")


__all__ = ["GraphApiClient"]
