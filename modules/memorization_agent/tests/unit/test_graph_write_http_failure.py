from __future__ import annotations

import asyncio

import httpx
import pytest

from modules.memorization_agent.application import pipeline_steps
from modules.memorization_agent.application.errors import AdapterError


def test_graph_write_http_failure_raises_when_required(monkeypatch):
    class _FailingClient:
        def __init__(self, *args, **kwargs) -> None:
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb) -> bool:
            return False

        async def post(self, *args, **kwargs):
            raise RuntimeError("network down")

    monkeypatch.setattr(httpx, "AsyncClient", _FailingClient)
    monkeypatch.setattr(pipeline_steps.VideoGraphMapper, "map", lambda *_args, **_kwargs: ([], []))

    ctx = {
        "video_path": "demo.mp4",
        "routing_ctx": {
            "tenant_id": "t1",
            "run_id": "r1",
            "user_id": ["u1"],
            "memory_domain": "demo",
        },
        "graph_write_required": True,
        "memory_api_url": "http://memory.local",
        "slice": {
            "segments": [
                {
                    "segment_id": "seg-1",
                    "source_id": "demo.mp4",
                    "start": 0.0,
                    "end": 1.0,
                    "index": 0,
                }
            ]
        },
        "detections": {},
        "evidences": [],
    }

    with pytest.raises(AdapterError):
        asyncio.run(pipeline_steps.step_write_memory(ctx))
