from __future__ import annotations

from typing import Any, Dict, Optional

import pytest


class _OkStore:
    async def health(self) -> Dict[str, Any]:
        return {"status": "ok"}


class _Resp:
    def __init__(self, status_code: int, json_data: Optional[Dict[str, Any]] = None) -> None:
        self.status_code = int(status_code)
        self._json_data = dict(json_data or {})

    def json(self) -> Dict[str, Any]:
        return dict(self._json_data)


@pytest.mark.anyio
async def test_health_check_includes_openrouter_and_disk_ok(monkeypatch, tmp_path) -> None:
    from modules.memory.application.service import MemoryService
    from modules.memory.infra.audit_store import AuditStore

    # OpenRouter OK + credits OK (>= min threshold)
    import httpx

    class _FakeAsyncClient:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self._timeout = kwargs.get("timeout")

        async def __aenter__(self) -> "_FakeAsyncClient":
            return self

        async def __aexit__(self, exc_type, exc: BaseException, tb) -> None:  # type: ignore[override]
            return None

        async def get(self, url: str, headers: Optional[Dict[str, str]] = None):
            if url.endswith("/auth/key"):
                return _Resp(200, {"data": {"label": "test"}})
            if url.endswith("/credits"):
                # Match real OpenRouter shape (observed): total_credits + total_usage
                return _Resp(200, {"data": {"total_credits": 16.0, "total_usage": 12.5}})
            return _Resp(404, {})

    monkeypatch.setattr(httpx, "AsyncClient", _FakeAsyncClient)

    # Disk OK
    import shutil
    import os
    from collections import namedtuple

    Usage = namedtuple("Usage", ["total", "used", "free"])
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Usage(1000, 100, 900 * 1024 * 1024))
    monkeypatch.setattr(os, "access", lambda p, mode: True)

    monkeypatch.setenv("OPENROUTER_API_KEY", "sk-test-1234")
    monkeypatch.setenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1")
    monkeypatch.setenv("MEMORY_HEALTH_OPENROUTER_MIN_USD", "1.0")
    monkeypatch.setenv("MEMORY_HEALTH_DISK_MIN_FREE_MB", "500")
    monkeypatch.setenv("MEMORY_HEALTH_DISK_PATH", str(tmp_path))

    svc = MemoryService(_OkStore(), _OkStore(), AuditStore({"sqlite_path": ":memory:"}))
    h = await svc.health_check()
    assert h["status"] == "ok"
    assert h["llm_provider"]["status"] == "ok"
    assert h["llm_provider"]["auth"]["status"] == "ok"
    assert h["llm_provider"]["balance"]["status"] == "ok"
    assert h["llm_provider"]["balance"]["remaining_usd"] == pytest.approx(3.5)
    assert h["disk"]["status"] == "ok"


@pytest.mark.anyio
async def test_health_check_fails_when_openrouter_key_missing(monkeypatch, tmp_path) -> None:
    from modules.memory.application.service import MemoryService
    from modules.memory.infra.audit_store import AuditStore

    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)
    monkeypatch.setenv("MEMORY_HEALTH_DISK_PATH", str(tmp_path))

    # Disk OK to isolate LLM failure
    import shutil
    import os
    from collections import namedtuple

    Usage = namedtuple("Usage", ["total", "used", "free"])
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Usage(1000, 100, 900 * 1024 * 1024))
    monkeypatch.setattr(os, "access", lambda p, mode: True)

    svc = MemoryService(_OkStore(), _OkStore(), AuditStore({"sqlite_path": ":memory:"}))
    h = await svc.health_check()
    assert h["status"] == "fail"
    assert h["llm_provider"]["status"] == "fail"
    assert h["llm_provider"]["error"] == "OPENROUTER_API_KEY_missing"


@pytest.mark.anyio
async def test_health_http_returns_503_when_unhealthy(monkeypatch, tmp_path) -> None:
    import importlib
    import sys
    from fastapi.testclient import TestClient

    srv = importlib.import_module("modules.memory.api.server")

    # Override global service with deterministic inmem instance
    from modules.memory.application.service import MemoryService
    from modules.memory.infra.audit_store import AuditStore

    import shutil
    import os
    from collections import namedtuple

    Usage = namedtuple("Usage", ["total", "used", "free"])
    monkeypatch.setattr(shutil, "disk_usage", lambda p: Usage(1000, 100, 900 * 1024 * 1024))
    monkeypatch.setattr(os, "access", lambda p, mode: True)
    monkeypatch.setenv("MEMORY_HEALTH_DISK_PATH", str(tmp_path))
    monkeypatch.delenv("OPENROUTER_API_KEY", raising=False)  # force unhealthy

    srv._svc = MemoryService(_OkStore(), _OkStore(), AuditStore({"sqlite_path": ":memory:"}))
    c = TestClient(srv.app)
    r = c.get("/health")
    assert r.status_code == 503
    body = r.json()
    assert body["status"] == "fail"
