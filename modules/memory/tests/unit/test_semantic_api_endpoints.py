from __future__ import annotations

from typing import Any, Dict

import pytest

fastapi = pytest.importorskip("fastapi")  # noqa: F401
from fastapi.testclient import TestClient


def _auth_disabled_settings() -> Dict[str, Any]:
    return {
        "enabled": False,
        "header": "X-API-Token",
        "token": "",
        "tenant_id": "",
        "token_map": {},
        "signing": {"required": False},
    }


def test_memory_explain_alias_works(monkeypatch) -> None:
    from modules.memory.api import server as srv

    class _ResolverStub:
        async def resolve_event_id(self, **_kwargs):
            return "e1", {"mode": "provided", "resolved_id": "e1"}

    class _GraphStub:
        async def explain_event_evidence(self, **_kwargs):
            return {"event": {"id": "e1"}, "utterances": [], "evidences": [], "knowledge": []}

    monkeypatch.setattr(srv, "_auth_settings", _auth_disabled_settings)
    monkeypatch.setattr(srv, "_semantic_api_enabled", lambda: True)
    monkeypatch.setattr(srv, "_get_semantic_resolver", lambda: _ResolverStub())
    monkeypatch.setattr(srv, "_get_graph_svc", lambda: _GraphStub())

    client = TestClient(srv.app)
    res = client.post("/memory/explain", headers={"X-Tenant-ID": "t1"}, json={"event_id": "e1"})

    assert res.status_code == 200
    assert res.json().get("event_id") == "e1"


def test_memory_explain_breaker_maps_to_503(monkeypatch) -> None:
    from modules.memory.api import server as srv

    class _ResolverStub:
        async def resolve_event_id(self, **_kwargs):
            return None, {"mode": "graph_search", "error": "circuit_breaker_open"}

    monkeypatch.setattr(srv, "_auth_settings", _auth_disabled_settings)
    monkeypatch.setattr(srv, "_semantic_api_enabled", lambda: True)
    monkeypatch.setattr(srv, "_get_semantic_resolver", lambda: _ResolverStub())

    client = TestClient(srv.app)
    res = client.post("/memory/explain", headers={"X-Tenant-ID": "t1"}, json={"event_text": "demo"})

    assert res.status_code == 503
