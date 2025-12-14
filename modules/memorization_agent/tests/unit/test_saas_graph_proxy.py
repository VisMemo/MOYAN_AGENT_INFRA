from __future__ import annotations

import asyncio
import socket
import threading
import time

import pytest
import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient

from modules.memorization_agent.api.saas_server import TenantAuth, create_app


def _free_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    _, port = s.getsockname()
    s.close()
    return int(port)


def _run_uvicorn(app: FastAPI, port: int) -> tuple[threading.Thread, uvicorn.Server]:
    cfg = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(cfg)
    t = threading.Thread(target=server.run, daemon=True)
    t.start()
    deadline = time.time() + 5.0
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                return t, server
        except OSError:
            time.sleep(0.05)
    raise RuntimeError("uvicorn_not_ready")


@pytest.mark.unit
def test_saas_graph_segments_proxies_tenant_header(monkeypatch):
    mem = FastAPI()

    @mem.get("/graph/v0/segments")
    async def segments(request: Request):
        tid = request.headers.get("x-tenant-id")
        if not tid:
            return JSONResponse({"error": "missing tenant"}, status_code=400)
        return {"ok": True, "tenant": tid, "limit": request.query_params.get("limit")}

    port = _free_port()
    t, server = _run_uvicorn(mem, port)
    monkeypatch.setenv("MEMA_MEMORY_API_BASE", f"http://127.0.0.1:{port}")

    saas = create_app(auth=TenantAuth({"k1": "tenant_a"}), cfg={})
    client = TestClient(saas)
    r = client.get("/v1/graph/segments?limit=12", headers={"x-api-key": "k1"})
    assert r.status_code == 200
    assert r.json()["tenant"] == "tenant_a"
    assert r.json()["limit"] == "12"

    server.should_exit = True
    t.join(timeout=2)


@pytest.mark.unit
def test_saas_graph_events_and_places_proxy_filters(monkeypatch):
    mem = FastAPI()

    @mem.get("/graph/v0/events")
    async def events(request: Request):
        qp = dict(request.query_params)
        return {"tenant": request.headers.get("x-tenant-id"), "qp": qp}

    @mem.get("/graph/v0/places")
    async def places(request: Request):
        qp = dict(request.query_params)
        return {"tenant": request.headers.get("x-tenant-id"), "qp": qp}

    port = _free_port()
    t, server = _run_uvicorn(mem, port)
    monkeypatch.setenv("MEMA_MEMORY_API_BASE", f"http://127.0.0.1:{port}")

    saas = create_app(auth=TenantAuth({"k1": "tenant_a"}), cfg={})
    client = TestClient(saas)

    r = client.get(
        "/v1/graph/events?segment_id=s1&entity_id=e1&place_id=p1&source_id=src"
        "&relation=CAUSES&layer=hypothesis&status=candidate&limit=7",
        headers={"x-api-key": "k1"},
    )
    assert r.status_code == 200
    data = r.json()
    assert data["tenant"] == "tenant_a"
    assert data["qp"]["segment_id"] == "s1"
    assert data["qp"]["entity_id"] == "e1"
    assert data["qp"]["place_id"] == "p1"
    assert data["qp"]["source_id"] == "src"
    assert data["qp"]["relation"] == "CAUSES"
    assert data["qp"]["layer"] == "hypothesis"
    assert data["qp"]["status"] == "candidate"
    assert data["qp"]["limit"] == "7"

    r2 = client.get(
        "/v1/graph/places?name=Lobby&segment_id=s1&covers_timeslice=ts_1&limit=9",
        headers={"x-api-key": "k1"},
    )
    assert r2.status_code == 200
    data2 = r2.json()
    assert data2["tenant"] == "tenant_a"
    assert data2["qp"]["name"] == "Lobby"
    assert data2["qp"]["segment_id"] == "s1"
    assert data2["qp"]["covers_timeslice"] == "ts_1"
    assert data2["qp"]["limit"] == "9"

    server.should_exit = True
    t.join(timeout=2)
