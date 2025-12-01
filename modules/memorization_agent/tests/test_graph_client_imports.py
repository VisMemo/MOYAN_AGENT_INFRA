from __future__ import annotations

from modules.memorization_agent.api.graph_client import GraphApiClient
from modules.memory.contracts.graph_models import GraphUpsertRequest


def test_graph_client_init_and_call_stub(monkeypatch):
    calls = {}

    def fake_post(url, json=None, headers=None, timeout=None):
        calls["url"] = url
        calls["headers"] = headers
        calls["json"] = json
        calls["timeout"] = timeout
        class R:
            status_code = 200
        return R()

    monkeypatch.setattr("requests.post", fake_post)

    client = GraphApiClient(api_base="http://localhost:8001", tenant_id="t1")
    req = GraphUpsertRequest()
    client.graph_upsert_v0(req)

    assert calls["url"].endswith("/graph/v0/upsert")
    assert calls["headers"].get("X-Tenant-ID") == "t1"
    assert isinstance(calls["json"], dict)
