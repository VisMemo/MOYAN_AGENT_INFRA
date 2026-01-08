from __future__ import annotations

from typing import Any, Dict

import pytest

fastapi = pytest.importorskip("fastapi")  # noqa: F401
from fastapi.testclient import TestClient

from modules.memory.infra.async_ingest_job_store import AsyncIngestJobStore


def _auth_disabled_settings() -> Dict[str, Any]:
    return {
        "enabled": False,
        "header": "X-API-Token",
        "token": "",
        "tenant_id": "",
        "token_map": {},
        "signing": {"required": False},
    }


def test_ingest_auto_exec_wait_returns_terminal(monkeypatch, tmp_path) -> None:
    from modules.memory.api import server as srv

    monkeypatch.setattr(srv, "_auth_settings", _auth_disabled_settings)
    db_path = tmp_path / "ingest_jobs.db"
    monkeypatch.setattr(srv, "ingest_store", AsyncIngestJobStore({"sqlite_path": str(db_path)}))

    async def _run_stub(*, job_id: str, **_kwargs):  # type: ignore[no-untyped-def]
        await srv.ingest_store.update_status(job_id, status="COMPLETED", stage="stage3", metrics_patch={"vector_points_written": 1})

    monkeypatch.setattr(srv, "_run_ingest_job", _run_stub)

    client = TestClient(srv.app)
    body = {
        "session_id": "sess-1",
        "user_tokens": ["u:1"],
        "memory_domain": "dialog",
        "turns": [{"role": "user", "content": "hi"}],
        "commit_id": "c1",
        "client_meta": {"memory_policy": "user", "user_id": "u:1", "llm_mode": "platform"},
    }
    res = client.post("/ingest/dialog/v1?wait=true&wait_timeout_ms=2000", headers={"X-Tenant-ID": "t1"}, json=body)
    assert res.status_code == 200
    data = res.json()
    assert data["job_id"]
    assert str(data["status"]).upper() == "COMPLETED"
    assert (data.get("metrics") or {}).get("vector_points_written") == 1


def test_ingest_default_returns_202(monkeypatch, tmp_path) -> None:
    from modules.memory.api import server as srv

    monkeypatch.setattr(srv, "_auth_settings", _auth_disabled_settings)
    db_path = tmp_path / "ingest_jobs.db"
    monkeypatch.setattr(srv, "ingest_store", AsyncIngestJobStore({"sqlite_path": str(db_path)}))

    async def _run_stub(*, job_id: str, **_kwargs):  # type: ignore[no-untyped-def]
        await srv.ingest_store.update_status(job_id, status="COMPLETED", stage="stage3")

    monkeypatch.setattr(srv, "_run_ingest_job", _run_stub)

    client = TestClient(srv.app)
    body = {
        "session_id": "sess-1",
        "user_tokens": ["u:1"],
        "memory_domain": "dialog",
        "turns": [{"role": "user", "content": "hi"}],
        "commit_id": "c1",
        "client_meta": {"memory_policy": "user", "user_id": "u:1", "llm_mode": "platform"},
    }
    res = client.post("/ingest/dialog/v1", headers={"X-Tenant-ID": "t1"}, json=body)
    assert res.status_code == 202
    data = res.json()
    assert data["job_id"]
    assert data.get("status_url")

