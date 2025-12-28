from __future__ import annotations

from datetime import date

from fastapi.testclient import TestClient

from modules.memorization_agent.adapters.usage_event_store import InMemoryUsageEventStore
from modules.memorization_agent.api.saas_server import create_app


def test_usage_daily_aggregate_in_memory_store() -> None:
    store = InMemoryUsageEventStore()
    day = "2025-01-02"
    ts = f"{day}T10:00:00+00:00"
    events = [
        {"event_id": "e1", "event_type": "request", "tenant_id": "t1", "timestamp": ts, "metrics": {"path": "/ingest/dialog/v1"}},
        {"event_id": "e2", "event_type": "request", "tenant_id": "t1", "timestamp": ts, "metrics": {"path": "/retrieval/dialog/v2"}},
        {"event_id": "e3", "event_type": "request", "tenant_id": "t1", "timestamp": ts, "metrics": {"path": "/search"}},
        {"event_id": "e4", "event_type": "request", "tenant_id": "t1", "timestamp": ts, "metrics": {"path": "/other"}},
        {
            "event_id": "e5",
            "event_type": "llm",
            "tenant_id": "t1",
            "timestamp": ts,
            "metrics": {"prompt_tokens": 10, "completion_tokens": 5},
        },
        {
            "event_id": "e6",
            "event_type": "write",
            "tenant_id": "t1",
            "timestamp": ts,
            "metrics": {"graph_nodes_written": 3, "vector_points_written": 4},
        },
    ]
    store.append_events(events)
    records = store.aggregate_daily(start_date=date(2025, 1, 2), end_date=date(2025, 1, 2))
    assert len(records) == 1
    rec = records[0]
    assert rec.tenant_id == "t1"
    assert rec.d == day
    assert rec.requests_ingest_total == 1
    assert rec.requests_retrieval_total == 1
    assert rec.requests_search_total == 1
    assert rec.requests_other_total == 1
    assert rec.llm_calls_total == 1
    assert rec.llm_tokens_in_total == 10
    assert rec.llm_tokens_out_total == 5
    assert rec.graph_nodes_written_total == 3
    assert rec.vector_points_written_total == 4
    saved = store.get_daily("t1", day)
    assert saved is not None
    assert saved.llm_calls_total == 1


def test_usage_daily_aggregate_endpoint() -> None:
    store = InMemoryUsageEventStore()
    app = create_app(usage_store=store)
    client = TestClient(app)
    ts = "2025-01-03T09:00:00+00:00"
    events = [
        {"event_id": "e10", "event_type": "request", "tenant_id": "t1", "timestamp": ts, "metrics": {"path": "/ingest/dialog/v1"}},
        {"event_id": "e11", "event_type": "llm", "tenant_id": "t1", "timestamp": ts, "metrics": {"prompt_tokens": 2, "completion_tokens": 3}},
    ]
    resp = client.post("/internal/usage/events", json={"events": events})
    assert resp.status_code == 200
    agg = client.post("/internal/usage/aggregate/daily", json={"start_date": "2025-01-03", "end_date": "2025-01-03"})
    assert agg.status_code == 200
    data = agg.json()
    assert data.get("count") == 1
    rec = data["records"][0]
    assert rec["tenant_id"] == "t1"
    assert rec["requests_ingest_total"] == 1
    assert rec["llm_calls_total"] == 1
