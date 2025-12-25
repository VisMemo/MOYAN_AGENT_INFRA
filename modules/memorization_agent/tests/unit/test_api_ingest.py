import asyncio
import os
import uuid
from dataclasses import dataclass

import httpx
import pytest

from modules.memorization_agent.api import server
from modules.memorization_agent.api.graph_client import GraphApiClient


def _asgi_transport(app):
    # httpx API compatibility across versions
    try:
        return httpx.ASGITransport(app=app)
    except Exception:  # pragma: no cover
        from httpx import ASGITransport  # type: ignore

        return ASGITransport(app=app)


@pytest.mark.asyncio
async def test_ingest_runs_pipeline(monkeypatch, tmp_path):
    async def _run():
        # prepare dummy video file
        video_path = tmp_path / "demo.mp4"
        video_path.write_text("data")
        monkeypatch.setenv("MEMA_DEMO_STRICT", "0")

        # reset in-memory task store
        async with server._TASK_LOCK:  # type: ignore[attr-defined]
            server._TASKS.clear()  # type: ignore[attr-defined]

        # stub runtime to avoid loading real configs/deps
        def fake_ensure_runtime():
            return object(), {"routing": {}, "pipeline": {}}, {}, object(), "http://memory.local"

        monkeypatch.setattr(server, "_ensure_runtime", fake_ensure_runtime)

        async def fake_run(path: str, routing_ctx):
            await asyncio.sleep(0)  # yield to event loop
            return {"ok": True, "path": path, "routing_ctx": routing_ctx}

        monkeypatch.setattr(server, "_run_pipeline", fake_run)

        async with httpx.AsyncClient(transport=_asgi_transport(server.app), base_url="http://test") as client:
            resp = await client.post(
                "/ingest",
                json={
                    "path": str(video_path),
                    "tenant_id": "t-test",
                    "run_id": f"r-{uuid.uuid4().hex}",
                    "user_ids": ["u1"],
                    "memory_domain": "demo",
                },
            )
            assert resp.status_code == 200
            task_id = resp.json()["task_id"]

            # give background task a tick
            await asyncio.sleep(0.05)
            status_resp = await client.get(f"/ingest/{task_id}")
            assert status_resp.status_code == 200
            status = status_resp.json()
            assert status["status"] == "succeeded"
            assert status["path"] == str(video_path)
            assert status["result"]["ok"] is True

            slim = await client.get(f"/ingest/{task_id}/status")
            assert slim.status_code == 200
            payload = slim.json()
            assert payload["task_id"] == task_id
            assert payload["status"] == "succeeded"
            assert payload["path"] == str(video_path)
            assert payload["queued_at"] is not None
            assert payload["started_at"] is not None
            assert payload["finished_at"] is not None
            # slim endpoint must not echo full result payload
            assert "result" not in payload
            assert payload["progress"]["routing_ctx"]["tenant_id"] == "t-test"

    await _run()


@pytest.mark.asyncio
async def test_run_pipeline_injects_graph_client(monkeypatch, tmp_path):
    class DummyOrch:
        def __init__(self):
            self.extra_ctx = None

        async def process_video(self, video_path, routing_ctx, extra_ctx):
            self.extra_ctx = extra_ctx
            return {"ok": True}

    @dataclass
    class DummyOrchCfg:
        artifacts_dir: str

    dummy_orch = DummyOrch()
    dummy_cfg = {"routing": {}, "pipeline": {}}
    dummy_sampling_log = {}
    dummy_orch_cfg = DummyOrchCfg(artifacts_dir=str(tmp_path))
    memory_api_url = "http://memory.local"

    def fake_ensure_runtime():
        return dummy_orch, dummy_cfg, dummy_sampling_log, dummy_orch_cfg, memory_api_url

    monkeypatch.setattr(server, "_ensure_runtime", fake_ensure_runtime)

    await server._run_pipeline(str(tmp_path / "demo.mp4"), {"tenant_id": "t-test"})

    extra_ctx = dummy_orch.extra_ctx or {}
    assert extra_ctx.get("memory_api_url") == memory_api_url
    assert extra_ctx.get("graph_write_required") is True
    assert isinstance(extra_ctx.get("memory_client"), GraphApiClient)
    assert extra_ctx["memory_client"].tenant_id == "t-test"


@pytest.mark.asyncio
async def test_ingest_missing_path(tmp_path):
    async def _run():
        async with httpx.AsyncClient(transport=_asgi_transport(server.app), base_url="http://test") as client:
            resp = await client.post(
                "/ingest",
                json={
                    "path": os.path.join(tmp_path, "nope.mp4"),
                    "tenant_id": "t-test",
                },
            )
            assert resp.status_code == 400
            assert resp.json()["detail"] == "path_not_found"

    await _run()
