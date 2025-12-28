from __future__ import annotations

import json
from typing import Any, Dict

import httpx

from omem import LLMUsageReporter


def _json_response(payload: Dict[str, Any], *, status_code: int = 200) -> httpx.Response:
    return httpx.Response(
        status_code=status_code,
        headers={"Content-Type": "application/json"},
        text=json.dumps(payload, ensure_ascii=False),
    )


def test_omem_llm_usage_reporter_posts_llm_event() -> None:
    seen: Dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["path"] = req.url.path
        seen["headers"] = dict(req.headers)
        seen["json"] = json.loads(req.content.decode("utf-8"))
        return _json_response({"accepted": 1, "deduped": 0})

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, timeout=5.0)

    reporter = LLMUsageReporter(
        base_url="http://control:8000",
        tenant_id="t1",
        api_key_id="key_1",
        internal_key="sekret",
        http=http,
    )

    event_id = reporter.emit(
        {
            "stage": "byok",
            "provider": "openai",
            "model": "gpt-4o-mini",
            "prompt_tokens": 10,
            "completion_tokens": 5,
            "total_tokens": 15,
            "request_id": "req_1",
            "call_index": 2,
        }
    )

    assert event_id and event_id.startswith("llm_")
    assert seen["path"] == "/internal/usage/events"
    assert seen["headers"].get("x-internal-key") == "sekret"

    body = seen["json"]
    assert isinstance(body.get("events"), list)
    evt = body["events"][0]
    assert evt["event_type"] == "llm"
    assert evt["tenant_id"] == "t1"
    assert evt["api_key_id"] == "key_1"
    assert evt["request_id"] == "req_1"
    metrics = evt["metrics"]
    assert metrics["stage"] == "byok"
    assert metrics["provider"] == "openai"
    assert metrics["model"] == "gpt-4o-mini"
    assert metrics["prompt_tokens"] == 10
    assert metrics["completion_tokens"] == 5
    assert metrics["total_tokens"] == 15
    assert metrics["tokens_missing"] is False
    assert metrics["call_index"] == 2


def test_omem_llm_usage_reporter_generates_request_id() -> None:
    seen: Dict[str, Any] = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["json"] = json.loads(req.content.decode("utf-8"))
        return _json_response({"accepted": 1, "deduped": 0})

    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, timeout=5.0)

    reporter = LLMUsageReporter(base_url="http://control:8000", tenant_id="t1", http=http)

    reporter.emit({"stage": "byok", "provider": "stub", "model": "stub"})

    evt = seen["json"]["events"][0]
    assert evt["request_id"].startswith("req_")
    assert evt["metrics"]["tokens_missing"] is True
