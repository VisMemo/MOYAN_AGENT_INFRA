from __future__ import annotations

from typing import Any, Dict

import httpx
import pytest

fastapi = pytest.importorskip("fastapi")  # noqa: F401
from fastapi import FastAPI, Request, Response
from fastapi.testclient import TestClient

from omem import MemoryClient

from modules.memory.application.ingest_jobs import IngestJobStore
from modules.memorization_agent.adapters.usage_event_store import InMemoryUsageEventStore
from modules.memorization_agent.api.saas_server import create_app as create_control_app
from modules.saas_gateway import UsageRequestMiddleware, prepare_forward_headers


def _asgi_transport(app):
    try:
        return httpx.ASGITransport(app=app)
    except Exception:  # pragma: no cover
        from httpx import ASGITransport  # type: ignore

        return ASGITransport(app=app)


def _sync_http_client(app) -> httpx.Client:
    client = TestClient(app)

    def handler(req: httpx.Request) -> httpx.Response:
        path = req.url.path
        if req.url.query:
            path = f"{path}?{req.url.query}"
        resp = client.request(req.method, path, headers=dict(req.headers), content=req.content)
        return httpx.Response(
            status_code=resp.status_code,
            headers=dict(resp.headers),
            content=resp.content,
        )

    transport = httpx.MockTransport(handler)
    return httpx.Client(transport=transport, base_url="http://test")


def _auth_disabled_settings() -> Dict[str, Any]:
    return {
        "enabled": False,
        "header": "X-API-Token",
        "token": "",
        "tenant_id": "",
        "token_map": {},
        "signing": {"required": False},
    }


def _auth_internal_settings() -> Dict[str, Any]:
    return {
        "enabled": True,
        "header": "X-API-Token",
        "token": "internal.jwt",
        "tenant_id": "tenant_a",
        "token_map": {},
        "jwt": {},
        "signing": {
            "required": True,
            "default_secret": "sigsecret",
            "header": "X-Signature",
            "timestamp_header": "X-Signature-Ts",
            "max_skew_seconds": 300,
            "secrets": {},
        },
    }


def test_direct_sdk_to_service_chain(monkeypatch) -> None:
    from modules.memory.api import server as mem_srv

    async def _retrieval_stub(_store, **_kwargs):
        return {"evidence": [{"id": "e1"}], "debug": {"executed_calls": []}}

    monkeypatch.setattr(mem_srv, "_auth_settings", _auth_disabled_settings)
    monkeypatch.setattr(mem_srv, "ingest_store", IngestJobStore({"sqlite_path": ":memory:"}))
    monkeypatch.setattr(mem_srv, "_schedule_ingest_job", lambda **_: None)
    monkeypatch.setattr(mem_srv, "retrieval", _retrieval_stub)

    http = _sync_http_client(mem_srv.app)
    client = MemoryClient(base_url="http://mem", tenant_id="t1", user_tokens=["u:1"], api_token="tok", http=http)
    session = client.session(session_id="sess-1")
    session.append_turn(role="user", text="hi")
    session.append_turn(role="assistant", text="hello")
    job = session.commit()
    assert job.job_id
    res = client.retrieve_dialog_v2(query="who am i", session_id="sess-1", topk=5, with_answer=False)
    assert isinstance(res.get("evidence"), list)


def test_gateway_control_plane_chain(monkeypatch) -> None:
    from modules.memory.api import server as mem_srv

    async def _retrieval_stub(_store, **_kwargs):
        return {"evidence": [{"id": "e1"}], "debug": {"executed_calls": []}}

    monkeypatch.setattr(mem_srv, "_auth_settings", _auth_internal_settings)
    monkeypatch.setattr(mem_srv, "ingest_store", IngestJobStore({"sqlite_path": ":memory:"}))
    monkeypatch.setattr(mem_srv, "_schedule_ingest_job", lambda **_: None)
    monkeypatch.setattr(mem_srv, "retrieval", _retrieval_stub)

    usage_store = InMemoryUsageEventStore()
    control_app = create_control_app(usage_store=usage_store)
    control_transport = _asgi_transport(control_app)

    async def _emit(event: Dict[str, Any]) -> None:
        async with httpx.AsyncClient(transport=control_transport, base_url="http://control") as client:
            await client.post("/internal/usage/events", json={"events": [event]})

    gateway_app = FastAPI()
    gateway_app.add_middleware(UsageRequestMiddleware, emit=_emit)
    mem_transport = _asgi_transport(mem_srv.app)

    @gateway_app.api_route("/{path:path}", methods=["POST"])
    async def _proxy(path: str, request: Request) -> Response:
        body = await request.body()
        forward_headers = prepare_forward_headers(
            headers=request.headers,
            internal_jwt="internal.jwt",
            tenant_id="tenant_a",
            request_id=request.headers.get("x-request-id"),
            api_key_id="api_key_1",
            signing_secret="sigsecret",
            path=f"/{path}",
            body=body,
        )
        async with httpx.AsyncClient(transport=mem_transport, base_url="http://mem") as client:
            resp = await client.request("POST", f"/{path}", headers=forward_headers, content=body)
        return Response(content=resp.content, status_code=resp.status_code, headers=dict(resp.headers))

    http = _sync_http_client(gateway_app)
    client = MemoryClient(base_url="http://gw", tenant_id="tenant_a", user_tokens=["u:1"], api_token="public", http=http)
    session = client.session(session_id="sess-1")
    session.append_turn(role="user", text="hi")
    session.append_turn(role="assistant", text="hello")
    job = session.commit()
    assert job.job_id
    res = client.retrieve_dialog_v2(query="who am i", session_id="sess-1", topk=5, with_answer=False)
    assert isinstance(res.get("evidence"), list)

    assert usage_store.count() >= 2
    ctrl_client = TestClient(control_app)
    agg = ctrl_client.post("/internal/usage/aggregate/daily", json={"days": 1})
    assert agg.status_code == 200
    records = agg.json().get("records") or []
    assert records
    rec = records[0]
    assert rec["requests_ingest_total"] >= 1
    assert rec["requests_retrieval_total"] >= 1
