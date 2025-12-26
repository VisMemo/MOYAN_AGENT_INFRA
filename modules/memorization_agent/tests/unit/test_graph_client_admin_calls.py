from __future__ import annotations

import asyncio

from modules.memorization_agent.api.graph_client import GraphApiClient


def test_graph_client_admin_calls(monkeypatch):
    calls = []

    class FakeResponse:
        status_code = 200
        text = '{"ok": true}'

        def json(self):
            return {"ok": True}

    class FakeAsyncClient:
        def __init__(self, **kwargs):
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            pass

        async def post(self, url, json=None, headers=None, **kwargs):
            calls.append({"url": url, "headers": headers, "json": json})
            return FakeResponse()

    monkeypatch.setattr("httpx.AsyncClient", FakeAsyncClient)
    monkeypatch.setenv("MEMA_MEMORY_ADMIN_TOKEN", "admin-token")

    client = GraphApiClient(api_base="http://localhost:8001", tenant_id="t1")

    asyncio.run(client.build_event_relations(source_id="demo.mp4", limit=50))
    asyncio.run(client.build_time_slices(source_id="demo.mp4", modality="video", modes=["media_window"]))
    asyncio.run(client.build_cooccurs(min_weight=2.0))
    asyncio.run(client.build_first_meetings(limit=123))

    assert calls[0]["url"].endswith("/graph/v0/admin/build_event_relations")
    assert calls[0]["headers"]["Authorization"] == "Bearer admin-token"
    assert calls[0]["json"]["source_id"] == "demo.mp4"
    assert calls[0]["json"]["limit"] == 50

    assert calls[1]["url"].endswith("/graph/v0/admin/build_timeslices")
    assert calls[1]["headers"]["Authorization"] == "Bearer admin-token"
    assert calls[1]["json"]["source_id"] == "demo.mp4"
    assert calls[1]["json"]["modality"] == "video"

    assert calls[2]["url"].endswith("/graph/v0/admin/build_cooccurs")
    assert calls[2]["headers"]["Authorization"] == "Bearer admin-token"
    assert calls[2]["json"]["min_weight"] == 2.0

    assert calls[3]["url"].endswith("/graph/v0/admin/build_first_meetings")
    assert calls[3]["headers"]["Authorization"] == "Bearer admin-token"
    assert calls[3]["json"]["limit"] == 123
