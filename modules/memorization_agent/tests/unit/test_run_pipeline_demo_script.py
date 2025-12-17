from __future__ import annotations

import json
from typing import Any, Dict

import httpx
import pytest

from demo.run_pipeline_demo import run_pipeline_demo


def _mock_mema_transport() -> httpx.MockTransport:
    state: Dict[str, Any] = {"polls": 0}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and request.url.path == "/ingest":
            body = json.loads(request.content.decode("utf-8"))
            assert body["tenant_id"] == "t-demo"
            assert body["user_ids"] == ["u:alice"]
            assert body["memory_domain"] == "video"
            return httpx.Response(200, json={"task_id": "run-1", "status": "queued"})

        if request.method == "GET" and request.url.path == "/ingest/run-1":
            state["polls"] += 1
            if state["polls"] < 2:
                return httpx.Response(200, json={"status": "running"})
            return httpx.Response(
                200,
                json={
                    "status": "succeeded",
                    "path": "/tmp/demo.mp4",
                    "routing_ctx": {
                        "tenant_id": "t-demo",
                        "user_id": ["u:alice"],
                        "memory_domain": "video",
                        "run_id": "run-1",
                    },
                    "result": {"ok": True},
                },
            )

        return httpx.Response(404, json={"detail": "not_found"})

    return httpx.MockTransport(handler)


def _mock_memory_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers.get("X-Tenant-ID") == "t-demo"
        if request.method == "POST" and request.url.path == "/search":
            body = json.loads(request.content.decode("utf-8"))
            assert body["query"] == "why did it happen"
            f = body["filters"]
            assert f["tenant_id"] == "t-demo"
            assert f["user_id"] == ["u:alice"]
            assert f["memory_domain"] == "video"
            assert f["run_id"] == "run-1"
            assert f["user_match"] == "all"
            return httpx.Response(200, json={"hits": [], "neighbors": {}, "trace": {"ok": True}})
        if request.method == "POST" and request.url.path == "/timeline_summary":
            body = json.loads(request.content.decode("utf-8"))
            assert body["filters"]["run_id"] == "run-1"
            return httpx.Response(200, json={"segments": [], "trace": {"ok": True}})
        if request.method == "GET" and request.url.path == "/graph/v0/places":
            return httpx.Response(200, json={"items": []})
        return httpx.Response(404, json={"detail": "not_found"})

    return httpx.MockTransport(handler)


async def test_run_pipeline_demo_happy_path(tmp_path):
    video = tmp_path / "demo.mp4"
    video.write_text("x")

    async with httpx.AsyncClient(base_url="http://mema", transport=_mock_mema_transport()) as mema:
        async with httpx.AsyncClient(base_url="http://memory", transport=_mock_memory_transport()) as memory:
            out = await run_pipeline_demo(
                mema=mema,
                memory=memory,
                video_path=str(video),
                tenant_id="t-demo",
                user_ids=["u:alice"],
                memory_domain="video",
                run_id=None,
                query="why did it happen",
                ingest_timeout_s=2.0,
                poll_interval_s=0.01,
            )

    assert out["ok"] is True
    assert out["resolved"]["run_id"] == "run-1"


async def test_run_pipeline_demo_missing_file(tmp_path):
    async def _run():
        async with httpx.AsyncClient(base_url="http://mema", transport=_mock_mema_transport()) as mema:
            async with httpx.AsyncClient(base_url="http://memory", transport=_mock_memory_transport()) as memory:
                await run_pipeline_demo(
                    mema=mema,
                    memory=memory,
                    video_path=str(tmp_path / "nope.mp4"),
                    tenant_id="t-demo",
                    user_ids=["u:alice"],
                    memory_domain="video",
                    run_id=None,
                    query="x",
                    ingest_timeout_s=0.1,
                    poll_interval_s=0.01,
                )

    with pytest.raises(FileNotFoundError):
        await _run()
