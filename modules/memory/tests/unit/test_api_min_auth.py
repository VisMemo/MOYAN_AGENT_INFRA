from __future__ import annotations

import os
import json


def test_min_auth_write_requires_token(monkeypatch):
    # enable auth via env
    monkeypatch.setenv("MEMORY_API_AUTH_ENABLED", "true")
    monkeypatch.setenv("MEMORY_API_TOKEN", "t-secret")
    from modules.memory.api.server import app  # import after env set
    from starlette.testclient import TestClient

    c = TestClient(app)
    payload = {"entries": [], "links": [], "upsert": True}

    # without token -> 401
    r = c.post("/write", json=payload)
    assert r.status_code == 401

    # with wrong token -> 401
    r = c.post("/write", json=payload, headers={"X-API-Token": "wrong"})
    assert r.status_code == 401

    # with correct token -> 200 (even with empty payload)
    r = c.post("/write", json=payload, headers={"X-API-Token": "t-secret"})
    assert r.status_code == 200

