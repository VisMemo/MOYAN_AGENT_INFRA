from __future__ import annotations

import pytest

from modules.memorization_agent.api.graph_client import GraphApiClient
from modules.memory.contracts.graph_models import GraphUpsertRequest


@pytest.mark.asyncio
async def test_graph_client_init_and_call_stub(monkeypatch):
    calls = {}

    class FakeResponse:
        status_code = 200
        text = '{"ok": true}'
        
        def json(self):
            return {"ok": True}
        
        def raise_for_status(self):
            pass

    class FakeAsyncClient:
        def __init__(self, **kwargs):
            calls["client_kwargs"] = kwargs

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, json=None, headers=None, **kwargs):
            calls["url"] = url
            calls["headers"] = headers
            calls["json"] = json
            return FakeResponse()

    monkeypatch.setattr("httpx.AsyncClient", FakeAsyncClient)

    client = GraphApiClient(api_base="http://localhost:8001", tenant_id="t1")
    req = GraphUpsertRequest()
    await client.graph_upsert_v0(req)

    assert calls["url"].endswith("/graph/v0/upsert")
    assert calls["headers"].get("X-Tenant-ID") == "t1"
    assert isinstance(calls["json"], dict)
