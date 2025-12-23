from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

import httpx

from omem import MemoryClient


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

    body = seen["json"]
    assert body["session_id"] == "sess_1"
    assert body["user_tokens"] == ["u:1"]
    assert body["memory_domain"] == "dialog"
    assert body["cursor"]["base_turn_id"] is None
    turns = body["turns"]
    assert [t["turn_id"] for t in turns] == ["t0001", "t0002"]
    assert [t["role"] for t in turns] == ["user", "assistant"]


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

