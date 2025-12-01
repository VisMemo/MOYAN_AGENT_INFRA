from __future__ import annotations

import requests
from modules.memory.contracts.graph_models import GraphUpsertRequest


class GraphApiClient:
    """Minimal client to call Memory Graph v0.1 HTTP endpoints."""

    def __init__(self, api_base: str, tenant_id: str, *, timeout: float = 10.0):
        self.api_base = api_base.rstrip("/")
        self.tenant_id = tenant_id
        self.timeout = float(timeout)

    def graph_upsert_v0(self, req: GraphUpsertRequest, *, tenant_id: str | None = None) -> None:
        tid = tenant_id or self.tenant_id
        url = f"{self.api_base}/graph/v0/upsert"
        requests.post(url, json=req.model_dump(), headers={"X-Tenant-ID": tid}, timeout=self.timeout)


__all__ = ["GraphApiClient"]
