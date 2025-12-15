from __future__ import annotations

import asyncio
import importlib
import types

import modules.memorization_agent.adapters.memory_adapter as memory_adapter
from modules.memorization_agent.application import metrics
from modules.memory.contracts.memory_models import MemoryEntry


class _Resp:
    def __init__(self, code: int, json_obj: dict | None = None):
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
    def __init__(self, resp: _Resp):
        self._resp = resp
        self.headers = {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    async def post(self, url: str, json: dict):
        return self._resp


async def test_memory_adapter_http_metrics(monkeypatch):
    importlib.reload(metrics)
    importlib.reload(memory_adapter)
    fake_httpx = types.SimpleNamespace()
    resp = _Resp(200, {"ok": True})
    fake_httpx.AsyncClient = lambda timeout, headers=None, **kwargs: _FakeClient(resp)  # type: ignore[attr-defined]
    monkeypatch.setitem(__import__("sys").modules, "httpx", fake_httpx)

    adapter = memory_adapter.MemoryAdapter(mode="http", base_url="http://unit.test")
    entry = MemoryEntry(
        kind="semantic",
        modality="text",
        contents=["x"],
        metadata={"run_id": "r1", "memory_domain": "demo", "user_id": ["u1"]},
    )
    await adapter.write([entry], [])

    text = metrics.metrics_text()
    assert "memorization_graph_builder_http_requests_total" in text
    assert "memorization_graph_builder_http_latency_ms" in text
