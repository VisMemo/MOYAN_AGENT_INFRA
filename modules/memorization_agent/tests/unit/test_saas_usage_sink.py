from __future__ import annotations

from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

from modules.memorization_agent.adapters.blob_store import LocalBlobStore
from modules.memorization_agent.adapters.job_store import InMemoryJobStore
from modules.memorization_agent.adapters.usage_event_store import InMemoryUsageEventStore
from modules.memorization_agent.api.saas_server import TenantAuth, create_app


@pytest.mark.unit
def test_saas_usage_sink_dedup(tmp_path) -> None:
    async def runner(_video_path: str, _routing_ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True}

    store = InMemoryUsageEventStore()
    app = create_app(
        auth=TenantAuth({"k1": "tenant_a"}),
        job_store=InMemoryJobStore(),
        blob_store=LocalBlobStore(str(tmp_path / "uploads")),
        usage_store=store,
        pipeline_runner=runner,
        cfg={},
    )
    client = TestClient(app)

    body = {
        "events": [
            {
                "event_id": "evt-1",
                "tenant_id": "tenant_a",
                "api_key_id": "k1",
                "event_type": "llm",
                "timestamp": "2025-01-01T00:00:00Z",
                "metrics": {"prompt_tokens": 1, "completion_tokens": 2},
            },
            {
                "event_id": "evt-1",
                "tenant_id": "tenant_a",
                "api_key_id": "k1",
                "event_type": "llm",
                "timestamp": "2025-01-01T00:00:00Z",
                "metrics": {"prompt_tokens": 1, "completion_tokens": 2},
            },
        ]
    }
    res = client.post("/internal/usage/events", json=body)
    assert res.status_code == 200
    assert res.json() == {"accepted": 1, "deduped": 1}
    assert store.count() == 1
    evt = store.get_event("evt-1")
    assert evt is not None
    assert evt.payload.get("prompt_tokens") == 1


@pytest.mark.unit
def test_saas_usage_sink_internal_key(tmp_path, monkeypatch) -> None:
    async def runner(_video_path: str, _routing_ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True}

    monkeypatch.setenv("MEMA_INTERNAL_KEY", "secret")
    store = InMemoryUsageEventStore()
    app = create_app(
        auth=TenantAuth({"k1": "tenant_a"}),
        job_store=InMemoryJobStore(),
        blob_store=LocalBlobStore(str(tmp_path / "uploads")),
        usage_store=store,
        pipeline_runner=runner,
        cfg={},
    )
    client = TestClient(app)
    body = {
        "events": [
            {
                "event_id": "evt-2",
                "tenant_id": "tenant_a",
                "event_type": "request",
                "timestamp": "2025-01-01T00:00:00Z",
            }
        ]
    }

    denied = client.post("/internal/usage/events", json=body)
    assert denied.status_code == 403

    ok = client.post("/internal/usage/events", headers={"x-internal-key": "secret"}, json=body)
    assert ok.status_code == 200
    assert ok.json()["accepted"] == 1
