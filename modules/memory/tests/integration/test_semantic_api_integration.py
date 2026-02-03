from __future__ import annotations

import importlib
import os
import sys
import time

import pytest
from starlette.testclient import TestClient


def _reload_server(monkeypatch, env: dict[str, str]):
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    sys.modules.pop("modules.memory.api.server", None)
    srv = importlib.import_module("modules.memory.api.server")
    monkeypatch.setitem(sys.modules, "modules.memory.api.server", srv)
    return srv


@pytest.mark.integration
def test_ingest_to_memory_explain_real_services(monkeypatch) -> None:
    if os.getenv("RUN_MEMORY_INTEGRATION") not in {"1", "true", "TRUE"}:
        pytest.skip("RUN_MEMORY_INTEGRATION!=1; skipping real-service integration test")

    srv = _reload_server(
        monkeypatch,
        {
            "MEMORY_API_SEMANTIC_ENABLED": "1",
            "MEMORY_API_AUTH_ENABLED": "0",
            "MEMORY_API_SIGNING_REQUIRED": "false",
        },
    )
    client = TestClient(srv.app)

    payload = {
        "session_id": f"int-sess-{int(time.time())}",
        "user_tokens": ["u:local"],
        "memory_domain": "dialog",
        "turns": [
            {"role": "user", "content": "下周一提醒我把合同草案发给阿芳。"},
            {"role": "assistant", "content": "好的，我会提醒你。"},
        ],
        "commit_id": "int-c1",
        "client_meta": {"memory_policy": "user", "user_id": "u:local", "llm_mode": "platform"},
    }

    res = client.post("/ingest/dialog/v1", headers={"X-Tenant-ID": "local"}, json=payload)
    assert res.status_code in (200, 202), res.text
    data = res.json()
    job_id = data.get("job_id")
    assert job_id

    status = None
    for _ in range(60):
        status = client.get(f"/ingest/jobs/{job_id}", headers={"X-Tenant-ID": "local"})
        assert status.status_code == 200, status.text
        status_data = status.json()
        if status_data.get("status") == "COMPLETED":
            break
        if status_data.get("status") in {"FAILED", "ERROR"}:
            pytest.fail(f"ingest failed: {status_data}")
        time.sleep(1)

    assert status is not None
    status_data = status.json()
    assert status_data.get("status") == "COMPLETED", status_data

    events = client.get("/graph/v0/events?limit=5", headers={"X-Tenant-ID": "local"})
    assert events.status_code == 200, events.text
    items = list((events.json() or {}).get("items") or [])
    assert items, "graph events empty after ingest"
    event_id = items[0].get("id") or items[0].get("event_id")
    assert event_id

    explain = client.post("/memory/explain", headers={"X-Tenant-ID": "local"}, json={"event_id": event_id})
    assert explain.status_code == 200, explain.text
