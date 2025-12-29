from __future__ import annotations

import json
import re
from typing import Any, Dict, List, Optional

import httpx
import pytest

from omem import MemoryClient
from omem.client import (
    RetryConfig,
    OmemAuthError,
    OmemForbiddenError,
    OmemPayloadTooLargeError,
    OmemQuotaExceededError,
    OmemServerError,
    OmemValidationError,
)


def _json_response(payload: Dict[str, Any], *, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        headers={"Content-Type": "application/json"},
        text=json.dumps(payload, ensure_ascii=False),
    )


def test_omem_commit_posts_ingest_dialog_v1_with_delta_turns() -> None:
    seen: Dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["method"] = req.method
        seen["path"] = req.url.path
        seen["headers"] = dict(req.headers)
        seen["json"] = json.loads(req.content.decode("utf-8"))
        return _json_response({"ok": True, "job_id": "job_1", "session_id": seen["json"]["session_id"], "status": "RECEIVED"})

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, timeout=5.0)

    c = MemoryClient(base_url="http://mem:8000", tenant_id="t1", user_tokens=["u:1"], api_token="tok", http=http)
    s = c.session(session_id="sess_1")
    s.append_turn(role="user", text="hi")
    s.append_turn(role="assistant", text="hello")

    h1 = s.commit()
    assert h1.job_id == "job_1"

    assert seen["method"] == "POST"
    assert seen["path"] == "/ingest/dialog/v1"
    assert seen["headers"].get("x-tenant-id") == "t1"
    assert seen["headers"].get("x-api-token") == "tok"
    assert seen["headers"].get("authorization") == "Bearer tok"
    assert seen["headers"].get("x-request-id")

    body = seen["json"]
    assert body["session_id"] == "sess_1"
    assert body["user_tokens"] == ["u:1"]
    assert body["memory_domain"] == "dialog"
    assert body["cursor"]["base_turn_id"] is None
    client_meta = body.get("client_meta") or {}
    assert client_meta.get("client_tz")
    assert client_meta.get("client_clock_source") == "device"
    turns = body["turns"]
    assert [t["turn_id"] for t in turns] == ["t0001", "t0002"]
    assert [t["role"] for t in turns] == ["user", "assistant"]
    for t in turns:
        ts = t.get("timestamp_iso")
        assert ts
        assert re.search(r"(Z|[+-]\d{2}:\d{2})$", ts)


def test_omem_commit_only_sends_new_turns_after_cursor() -> None:
    calls: List[Dict[str, Any]] = []

    def handler(req: httpx.Request) -> httpx.Response:
        body = json.loads(req.content.decode("utf-8"))
        calls.append({"path": req.url.path, "turn_ids": [t["turn_id"] for t in body.get("turns") or []], "cursor": body.get("cursor")})
        return _json_response({"ok": True, "job_id": f"job_{len(calls)}", "session_id": body["session_id"], "status": "RECEIVED"})

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, timeout=5.0)

    c = MemoryClient(base_url="http://mem:8000", tenant_id="t1", user_tokens=["u:1"], http=http)
    s = c.session(session_id="sess_1")
    s.append_turn(role="user", text="t1")
    s.append_turn(role="assistant", text="t2")

    s.commit()
    assert calls[0]["turn_ids"] == ["t0001", "t0002"]
    assert calls[0]["cursor"]["base_turn_id"] is None

    s.append_turn(role="user", text="t3")
    s.commit()
    assert calls[1]["turn_ids"] == ["t0003"]
    assert calls[1]["cursor"]["base_turn_id"] == "t0002"


def test_omem_retrieve_posts_retrieval_dialog_v2() -> None:
    seen: Dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["path"] = req.url.path
        seen["json"] = json.loads(req.content.decode("utf-8"))
        return _json_response({"ok": True, "evidence": [{"id": "e1", "text": "x"}], "debug": {"executed_calls": []}})

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, timeout=5.0)

    c = MemoryClient(base_url="http://mem:8000", tenant_id="t1", user_tokens=["u:1"], http=http)
    res = c.retrieve_dialog_v2(query="who am i", session_id="sess_1", topk=15, debug=True)

    assert seen["path"] == "/retrieval/dialog/v2"
    assert seen["json"]["strategy"] == "dialog_v2"
    assert seen["json"]["query"] == "who am i"
    assert seen["json"]["topk"] == 15
    assert seen["json"]["run_id"] == "sess_1"
    assert isinstance(res.get("evidence"), list)


def test_omem_session_sync_cursor_updates_next_turn_index() -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.startswith("/ingest/sessions/"):
            return _json_response({"session_id": "sess_1", "cursor_committed": "t0012", "latest_job_id": "job_x", "latest_status": "COMPLETED"})
        return _json_response({}, status_code=404)

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, timeout=5.0)

    c = MemoryClient(base_url="http://mem:8000", tenant_id="t1", user_tokens=["u:1"], http=http)
    s = c.session(session_id="sess_1")
    cursor = s.sync_cursor_from_server()
    assert cursor == "t0012"
    t = s.append_turn(role="user", text="next")
    assert t.turn_id == "t0013"


def test_omem_retries_on_rate_limit() -> None:
    calls = {"count": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(
                status_code=429,
                headers={"Retry-After": "0", "Content-Type": "application/json"},
                text=json.dumps({"error": "rate_limit_exceeded"}),
            )
        return _json_response({"ok": True, "evidence": []})

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, timeout=5.0)

    c = MemoryClient(
        base_url="http://mem:8000",
        tenant_id="t1",
        user_tokens=["u:1"],
        http=http,
        retry_config=RetryConfig(max_retries=1, base_backoff_seconds=0.0, max_wait_seconds=0.0),
    )
    res = c.retrieve_dialog_v2(query="retry me")
    assert res.get("ok") is True
    assert calls["count"] == 2


@pytest.mark.parametrize(
    ("status_code", "exc_type"),
    [
        (400, OmemValidationError),
        (401, OmemAuthError),
        (402, OmemQuotaExceededError),
        (403, OmemForbiddenError),
        (413, OmemPayloadTooLargeError),
        (500, OmemServerError),
    ],
)
def test_omem_error_classification(status_code: int, exc_type: type[Exception]) -> None:
    def handler(req: httpx.Request) -> httpx.Response:
        return httpx.Response(
            status_code=status_code,
            headers={"Content-Type": "application/json"},
            text=json.dumps({"error": f"err_{status_code}"}),
        )

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, timeout=5.0)
    c = MemoryClient(
        base_url="http://mem:8000",
        tenant_id="t1",
        user_tokens=["u:1"],
        http=http,
        retry_config=RetryConfig(max_retries=0),
    )

    with pytest.raises(exc_type):
        c.retrieve_dialog_v2(query="boom")


def test_omem_retries_on_503_then_succeeds() -> None:
    calls = {"count": 0}

    def handler(req: httpx.Request) -> httpx.Response:
        calls["count"] += 1
        if calls["count"] == 1:
            return httpx.Response(
                status_code=503,
                headers={"Content-Type": "application/json", "Retry-After": "0"},
                text=json.dumps({"error": "service_unavailable"}),
            )
        return _json_response({"ok": True})

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, timeout=5.0)
    c = MemoryClient(
        base_url="http://mem:8000",
        tenant_id="t1",
        user_tokens=["u:1"],
        http=http,
        retry_config=RetryConfig(max_retries=1, base_backoff_seconds=0.0, max_wait_seconds=0.0),
    )

    res = c.retrieve_dialog_v2(query="retry 503")
    assert res.get("ok") is True
    assert calls["count"] == 2
