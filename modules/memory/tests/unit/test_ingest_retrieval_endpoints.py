from __future__ import annotations

from typing import Any, Dict

import pytest

fastapi = pytest.importorskip("fastapi")  # noqa: F401
from fastapi.testclient import TestClient

from modules.memory.application.ingest_jobs import IngestJobStore


def _auth_disabled_settings() -> Dict[str, Any]:
    return {
        "enabled": False,
        "header": "X-API-Token",
        "token": "",
        "tenant_id": "",
        "token_map": {},
        "signing": {"required": False},
    }


def test_ingest_dialog_v1_creates_job_and_status(monkeypatch) -> None:
    from modules.memory.api import server as srv

    monkeypatch.setattr(srv, "_auth_settings", _auth_disabled_settings)
    monkeypatch.setattr(srv, "ingest_store", IngestJobStore({"sqlite_path": ":memory:"}))
    monkeypatch.setattr(srv, "_schedule_ingest_job", lambda **_: None)

    client = TestClient(srv.app)
    body = {
        "session_id": "sess-1",
        "user_tokens": ["u:1"],
        "memory_domain": "dialog",
        "turns": [
            {"turn_id": "t0001", "role": "user", "text": "hi"},
            {"turn_id": "t0002", "role": "assistant", "text": "hello"},
        ],
        "commit_id": "c1",
        "cursor": {"base_turn_id": None},
    }
    res = client.post("/ingest/dialog/v1", headers={"X-Tenant-ID": "t1"}, json=body)
    assert res.status_code == 200
    job_id = res.json().get("job_id")
    assert job_id

    job = client.get(f"/ingest/jobs/{job_id}", headers={"X-Tenant-ID": "t1"})
    assert job.status_code == 200
    payload = job.json()
    assert payload["status"] == "RECEIVED"
    assert payload["session_id"] == "sess-1"
    assert payload["time_quality"] == "logical_only"
    assert payload["clock_skew_s"] is None
    assert payload["server_received_at_utc"]

    sess = client.get("/ingest/sessions/sess-1", headers={"X-Tenant-ID": "t1"})
    assert sess.status_code == 200
    sdata = sess.json()
    assert sdata["cursor_committed"] == "t0002"
    assert sdata["time_quality_summary"] == "logical_only"


def test_retrieval_dialog_v2_calls_retrieval(monkeypatch) -> None:
    from modules.memory.api import server as srv

    called: Dict[str, Any] = {}

    async def _retrieval_stub(_store, **kwargs):
        called.update(kwargs)
        return {"evidence": [{"id": "e1"}], "debug": {"executed_calls": []}}

    monkeypatch.setattr(srv, "_auth_settings", _auth_disabled_settings)
    monkeypatch.setattr(srv, "retrieval", _retrieval_stub)

    client = TestClient(srv.app)
    body = {
        "query": "who am i",
        "user_tokens": ["u:1"],
        "memory_domain": "dialog",
        "run_id": "sess-1",
        "strategy": "dialog_v2",
        "topk": 12,
        "debug": True,
        "with_answer": False,
        "task": "L1",
        "backend": "tkg",
        "tkg_explain": True,
    }
    res = client.post("/retrieval/dialog/v2", headers={"X-Tenant-ID": "t1"}, json=body)
    assert res.status_code == 200
    assert called["strategy"] == "dialog_v2"
    assert called["topk"] == 12
    assert called["run_id"] == "sess-1"
    assert called["task"] == "L1"
