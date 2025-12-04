from __future__ import annotations

import os

from modules.memorization_agent.application.services.routing import build_routing_context


def test_build_routing_context_builds_headers_and_trace(tmp_path):
    cfg = {
        "routing": {
            "tenant_id": "tenant-x",
            "default_user": ["u0"],
            "rules": [
                {"if_path_prefix": str(tmp_path), "memory_domain": "work", "user_id_append": ["alice"]}
            ],
        },
        "pipeline": {"enable_diarization": True, "fps": 7},
        "memory": {"mode": "http", "base_url": "http://127.0.0.1:8000"},
    }
    video_path = os.path.join(tmp_path, "vid.mp4")

    ctx = build_routing_context(
        cfg,
        video_path,
        run_id="rid-1",
        trace_id="trace-1",
    )

    assert ctx.tenant_id == "tenant-x"
    assert ctx.user_ids == ["u0", "alice"]
    assert ctx.memory_domain == "work"
    assert ctx.run_id == "rid-1"
    assert ctx.trace_id == "trace-1"

    headers = ctx.to_headers()
    assert headers["X-Tenant-ID"] == "tenant-x"
    assert headers["X-Run-ID"] == "rid-1"
    assert headers["X-User-ID"] == "u0,alice"

    ctx_dict = ctx.as_dict()
    assert ctx_dict["fps"] == 7
    assert ctx_dict["enable_diarization"] is True
    assert ctx_dict["memory_base_url"].startswith("http")
    assert ctx_dict["routing_headers"] == headers
