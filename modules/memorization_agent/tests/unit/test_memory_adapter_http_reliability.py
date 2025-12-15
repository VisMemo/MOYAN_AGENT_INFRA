from __future__ import annotations

import types
import asyncio
from typing import Any, Dict, List

import pytest

from modules.memorization_agent.adapters.memory_adapter import MemoryAdapter
from modules.memory.contracts.memory_models import MemoryEntry, Edge


class _Resp:
    def __init__(self, code: int, json_obj: Dict[str, Any] | None = None):
        self.status_code = code
        self._json = json_obj or {}
        self.headers = {"content-type": "application/json"}
        self.text = str(self._json)

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")

    def json(self):
        return self._json


class _FakeClient:
    def __init__(self, timeout: int, headers: Dict[str, str], **kwargs: Any):
        # store headers for inspection
        self.headers = headers
        self._queue: List[_Resp] = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def set_queue(self, resp_list: List[_Resp]):
        self._queue = list(resp_list)

    async def post(self, url: str, json: Dict[str, Any]):
        if not self._queue:
            # default success
            return _Resp(200, {"ok": True})
        return self._queue.pop(0)


async def test_http_write_retries_and_idempotency(monkeypatch):
    # Build a fake httpx module with AsyncClient
    fake_httpx = types.SimpleNamespace()
    holder = {"client": None}

    def _client_factory(timeout: int, headers: Dict[str, str], **kwargs: Any):
        c = _FakeClient(timeout, headers)
        holder["client"] = c
        return c

    fake_httpx.AsyncClient = _client_factory  # type: ignore[attr-defined]

    monkeypatch.setitem(__import__("sys").modules, "httpx", fake_httpx)

    # Prepare adapter in http mode
    ad = MemoryAdapter(mode="http", base_url="http://unit.test")
    e = MemoryEntry(
        kind="semantic",
        modality="text",
        contents=["x"],
        metadata={"run_id": "r1", "memory_domain": "demo", "user_id": ["u1"]},
    )
    # queue: two transient 500, then 200
    client = _FakeClient(timeout=30, headers={})
    client.set_queue([_Resp(500), _Resp(502), _Resp(200, {"version": "v", "count": 1})])
    holder["client"] = client

    # monkeypatch the factory to return our preconfigured client with queue behavior
    def _client_factory_with_queue(timeout: int, headers: Dict[str, str], **kwargs: Any):
        client.headers = headers
        return client

    fake_httpx.AsyncClient = _client_factory_with_queue  # type: ignore[attr-defined]

    res = await ad.write([e], [])
    assert res.get("version") == "v"
    # idempotency key present in headers
    assert "Idempotency-Key" in client.headers


async def test_http_write_attaches_routing_headers(monkeypatch):
    fake_httpx = types.SimpleNamespace()
    captured_headers = {}

    def _client_factory(timeout: int, headers: Dict[str, str], **kwargs: Any):
        captured_headers.update(headers)
        return _FakeClient(timeout, headers)

    fake_httpx.AsyncClient = _client_factory  # type: ignore[attr-defined]
    monkeypatch.setitem(__import__("sys").modules, "httpx", fake_httpx)

    adapter = MemoryAdapter(mode="http", base_url="http://unit.test")
    adapter.set_routing_headers(
        {"X-Tenant-ID": "t-1", "X-Run-ID": "r-1", "X-User-ID": "u-1,u-2"}
    )

    entry = MemoryEntry(
        kind="semantic",
        modality="text",
        contents=["hello"],
        metadata={"run_id": "r-1", "memory_domain": "demo", "user_id": ["u-1", "u-2"]},
    )

    await adapter.write([entry], [])

    assert captured_headers["X-Tenant-ID"] == "t-1"
    assert captured_headers["X-Run-ID"] == "r-1"
    assert captured_headers["X-User-ID"] == "u-1,u-2"
    assert "Idempotency-Key" in captured_headers
