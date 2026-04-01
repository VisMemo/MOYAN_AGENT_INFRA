from __future__ import annotations

import json
from typing import Any, Dict, List

import pytest

from benchmark.shared.adapters.base import Query
from benchmark.shared.adapters.moyan_memory_qa_adapter import MoyanMemoryQAAdapter


class _FakeResponse:
    def __init__(self, payload: Dict[str, Any]) -> None:
        self._payload = payload
        self.status_code = 200

    def raise_for_status(self) -> None:
        return None

    def json(self) -> Dict[str, Any]:
        return {"hits": []}


def _make_fake_post(calls: List[Dict[str, Any]]):
    def _fake_post(url: str, *, headers: Dict[str, str], data: bytes, timeout: float):  # type: ignore[no-untyped-def]
        payload = json.loads(data.decode("utf-8"))
        calls.append({"url": url, "headers": headers, "payload": payload, "timeout": timeout})
        return _FakeResponse(payload)

    return _fake_post


@pytest.mark.parametrize(
    ("sample_id", "expected_user_filter"),
    [
        ("conv-26", ["locomo_user_conv-26"]),
        (None, None),
    ],
)
def test_execute_fixed_3way_search_applies_user_filter_when_sample_id_present(
    monkeypatch: pytest.MonkeyPatch,
    sample_id: str | None,
    expected_user_filter: List[str] | None,
) -> None:
    calls: List[Dict[str, Any]] = []
    monkeypatch.setattr(
        "benchmark.shared.adapters.moyan_memory_qa_adapter.requests.post",
        _make_fake_post(calls),
    )

    adapter = MoyanMemoryQAAdapter(base_url="http://fake", tenant_id="locomo_bench")
    query = Query(
        query_id="q1",
        text="hello",
        task="L1",
        metadata=({"sample_id": sample_id} if sample_id else {}),
        top_k=5,
    )

    adapter._execute_fixed_3way_search(query)

    # Fact search + Event search
    assert len(calls) == 2
    fact_payload = calls[0]["payload"]
    event_payload = calls[1]["payload"]

    if expected_user_filter is None:
        assert "user_id" not in fact_payload["filters"]
        assert "user_id" not in event_payload["filters"]
        assert "user_match" not in fact_payload["filters"]
        assert "user_match" not in event_payload["filters"]
    else:
        assert fact_payload["filters"]["user_id"] == expected_user_filter
        assert event_payload["filters"]["user_id"] == expected_user_filter
        assert fact_payload["filters"]["user_match"] == "all"
        assert event_payload["filters"]["user_match"] == "all"
