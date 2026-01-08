from __future__ import annotations

import asyncio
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


def test_ingest_wait_timeout_marks_timed_out(monkeypatch, tmp_path) -> None:
    from modules.memory.api import server as srv

    monkeypatch.setattr(srv, "_auth_settings", _auth_disabled_settings)
    db_path = tmp_path / "ingest_jobs.db"
    monkeypatch.setattr(srv, "ingest_store", AsyncIngestJobStore({"sqlite_path": str(db_path)}))
    monkeypatch.setattr(srv, "_INGEST_AUTO_EXECUTE_ENABLED", True)

    async def _run_stub(*, job_id: str, **_kwargs):  # type: ignore[no-untyped-def]
        # Do not complete within the wait timeout; endpoint should return 202 + wait_timed_out.
        await asyncio.sleep(0.2)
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
    res = client.post("/ingest/dialog/v1?wait=true&wait_timeout_ms=10", headers={"X-Tenant-ID": "t1"}, json=body)
    assert res.status_code == 202
    data = res.json()
    assert data["job_id"]
    assert data.get("wait_requested") is True
    assert data.get("wait_eligible") is True
    assert data.get("wait_timed_out") is True


def test_ingest_wait_requires_auto_execute(monkeypatch, tmp_path) -> None:
    from modules.memory.api import server as srv

    monkeypatch.setattr(srv, "_auth_settings", _auth_disabled_settings)
    db_path = tmp_path / "ingest_jobs.db"
    monkeypatch.setattr(srv, "ingest_store", AsyncIngestJobStore({"sqlite_path": str(db_path)}))
    monkeypatch.setattr(srv, "_INGEST_AUTO_EXECUTE_ENABLED", False)

    client = TestClient(srv.app)
    body = {
        "session_id": "sess-1",
        "user_tokens": ["u:1"],
        "memory_domain": "dialog",
        "turns": [{"role": "user", "content": "hi"}],
        "commit_id": "c1",
        "client_meta": {"memory_policy": "user", "user_id": "u:1", "llm_mode": "platform"},
    }
    res = client.post("/ingest/dialog/v1?wait=true&wait_timeout_ms=50", headers={"X-Tenant-ID": "t1"}, json=body)
    assert res.status_code == 400
    assert res.json().get("detail") == "auto_execute_disabled"
