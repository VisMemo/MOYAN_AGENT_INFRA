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
            # DEBUG: Dump graph upsert payload
            try:
                import json
                import time
                import os
                debug_dir = "/home/boshenzh/.gemini/antigravity/brain/19b346b3-6b9e-46f8-a654-15a92a329021/vlm_viz"
                os.makedirs(debug_dir, exist_ok=True)
                dump_path = f"{debug_dir}/graph_upsert_{int(time.time())}.json"
                with open(dump_path, "w") as f:
                    json.dump(req.model_dump(mode="json"), f, indent=2)
                print(f"[Graph Viz] Dumped graph upsert to {dump_path}")
            except Exception as e:
                print(f"[Graph Viz] Failed to dump graph upsert: {e}")

            resp = await client.post(
                url,
                json=req.model_dump(mode="json"),
                headers={"X-Tenant-ID": tid, "Content-Type": "application/json"},
            )
            if resp.status_code != 200:
                raise RuntimeError(f"Graph upsert failed: {resp.status_code} {resp.text}")


__all__ = ["GraphApiClient"]
