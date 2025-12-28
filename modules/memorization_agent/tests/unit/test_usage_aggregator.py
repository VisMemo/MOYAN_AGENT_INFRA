from __future__ import annotations

from datetime import datetime, timezone

from modules.memorization_agent.adapters.usage_event_store import InMemoryUsageEventStore
from modules.memorization_agent.application.usage_aggregator import UsageAggregator, UsageAggregatorConfig


def test_usage_aggregator_run_once_uses_days_window() -> None:
    store = InMemoryUsageEventStore()
    ts = "2025-02-03T12:00:00+00:00"
    store.append_events(
        [
            {
                "event_id": "e1",
                "event_type": "request",
                "tenant_id": "t1",
                "timestamp": ts,
                "metrics": {"path": "/ingest/dialog/v1"},
            }
        ]
    )
    cfg = UsageAggregatorConfig(enabled=True, days=1)
    agg = UsageAggregator(store, cfg)
    now = datetime(2025, 2, 3, 23, 59, tzinfo=timezone.utc)
    records = agg.run_once(now=now)
    assert len(records) == 1
    assert records[0].tenant_id == "t1"
    assert records[0].requests_ingest_total == 1
