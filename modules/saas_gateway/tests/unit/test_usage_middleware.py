from __future__ import annotations

import hashlib

from starlette.testclient import TestClient

from modules.saas_gateway.usage import UsageRequestConfig, UsageRequestMiddleware, build_request_usage_event


def test_build_request_usage_event_id() -> None:
    event = build_request_usage_event(
        tenant_id="t1",
        api_key_id="k1",
        request_id="req-1",
        path="/ingest/dialog/v1",
        method="POST",
        status=200,
        latency_ms=12,
        request_bytes=10,
        response_bytes=5,
    )
    seed = "t1|k1|req-1"
    expected = f"request_{hashlib.sha256(seed.encode()).hexdigest()[:32]}"
    assert event["event_id"] == expected
    assert event["metrics"]["status"] == 200


def test_usage_request_middleware_emits_event() -> None:
    events = []

    async def _emit(event):
        events.append(event)

    async def app(scope, receive, send):
        if scope["type"] != "http":
            return
        await send({"type": "http.response.start", "status": 200, "headers": []})
        await send({"type": "http.response.body", "body": b"ok"})

    cfg = UsageRequestConfig()
    wrapped = UsageRequestMiddleware(app, emit=_emit, config=cfg)
    client = TestClient(wrapped)

    res = client.post(
        "/ingest/dialog/v1",
        headers={
            "x-tenant-id": "t1",
            "x-api-key-id": "k1",
            "x-request-id": "req-1",
        },
        content=b"abc",
    )
    assert res.status_code == 200
    assert len(events) == 1
    evt = events[0]
    assert evt["event_type"] == "request"
    assert evt["metrics"]["request_bytes"] == 3
    assert evt["metrics"]["response_bytes"] == 2
