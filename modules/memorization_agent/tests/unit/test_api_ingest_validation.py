from __future__ import annotations

import asyncio

import httpx

from modules.memorization_agent.api import server


def _asgi_transport(app):
    try:
        return httpx.ASGITransport(app=app)
    except Exception:  # pragma: no cover
        from httpx import ASGITransport  # type: ignore

        return ASGITransport(app=app)


def test_ingest_requires_tenant_id(tmp_path, monkeypatch):
    async def _run():
        video = tmp_path / "demo.mp4"
        video.write_text("data")

        def fake_ensure_runtime():
            return object(), {"routing": {}, "pipeline": {}}, {}, object(), "http://memory.local"

        monkeypatch.setattr(server, "_ensure_runtime", fake_ensure_runtime)

        async with httpx.AsyncClient(transport=_asgi_transport(server.app), base_url="http://test") as client:
            resp = await client.post("/ingest", json={"path": str(video)})
            assert resp.status_code == 400
            assert resp.json()["detail"] == "missing_tenant_id"

    asyncio.run(_run())


def test_ingest_demo_strict_requires_llm(tmp_path, monkeypatch):
    async def _run():
        video = tmp_path / "demo.mp4"
        video.write_text("data")

        monkeypatch.setenv("MEMA_DEMO_STRICT", "1")

        def fake_ensure_runtime():
            return object(), {"routing": {}, "pipeline": {}}, {}, object(), "http://memory.local"

        monkeypatch.setattr(server, "_ensure_runtime", fake_ensure_runtime)

        def fake_routing_with_overrides(*args, **kwargs):
            return {"enable_llm_semantic": False, "enable_diarization": True}

        monkeypatch.setattr(server, "_routing_with_overrides", fake_routing_with_overrides)

        async with httpx.AsyncClient(transport=_asgi_transport(server.app), base_url="http://test") as client:
            resp = await client.post("/ingest", json={"path": str(video), "tenant_id": "t-test"})
            assert resp.status_code == 400
            assert resp.json()["detail"] == "llm_semantic_required"

    asyncio.run(_run())
