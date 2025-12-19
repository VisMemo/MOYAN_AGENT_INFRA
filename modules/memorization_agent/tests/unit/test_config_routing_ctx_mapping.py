from __future__ import annotations

import os
from modules.memorization_agent.application.config import build_routing_ctx


def test_build_routing_ctx_injects_llm_semantic_and_keys(tmp_path, monkeypatch):
    # Ensure global env does not leak into this unit test.
    monkeypatch.delenv("MEMA_PIPELINE_LLM_SEMANTIC_ENABLE", raising=False)
    monkeypatch.delenv("MEMA_PIPELINE_ENABLE_DIARIZATION", raising=False)
    monkeypatch.delenv("MEMA_PIPELINE_ENABLE_OBJECT", raising=False)
    monkeypatch.delenv("MEMA_PIPELINE_ENABLE_SCENE", raising=False)
    monkeypatch.delenv("MEMA_MEMORY_MODE", raising=False)
    monkeypatch.delenv("MEMA_MEMORY_BASE_URL", raising=False)

    cfg = {
        "routing": {
            "default_user": ["u0"],
            "rules": [
                {"if_path_prefix": str(tmp_path), "memory_domain": "work", "user_id_append": ["alice"]}
            ],
        },
        "pipeline": {
            "enable_diarization": True,
            "fps": 7,
            "llm_semantic": {
                "enable": True,
                "provider": "m3_style",
                "max_samples_per_type": 2,
                "max_text_len": 80,
            },
        },
        "memory": {"mode": "http", "base_url": "http://127.0.0.1:8000"},
    }
    video_path = os.path.join(tmp_path, "vid.mp4")
    ctx = build_routing_ctx(cfg, video_path)

    assert ctx["user_id"] == ["u0", "alice"]
    assert ctx["memory_domain"] == "work"
    assert ctx["run_id"] == "vid.mp4"
    assert ctx["enable_diarization"] is True
    assert ctx["memory_mode"] == "http"
    assert ctx["memory_base_url"].startswith("http")
    assert ctx["fps"] == 7
    assert ctx["enable_llm_semantic"] is True
    assert ctx["llm_provider_name"] == "m3_style"
    assert ctx["llm_semantic"]["max_samples_per_type"] == 2
    assert ctx["llm_semantic"]["max_text_len"] == 80


def test_build_routing_ctx_env_override_disables_llm_semantic(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMA_PIPELINE_LLM_SEMANTIC_ENABLE", "false")
    cfg = {
        "routing": {"default_user": ["u0"]},
        "pipeline": {"llm_semantic": {"enable": True, "provider": "m3_style"}},
        "memory": {"mode": "local"},
    }
    video_path = os.path.join(tmp_path, "vid.mp4")
    ctx = build_routing_ctx(cfg, video_path)
    assert ctx["enable_llm_semantic"] is False


def test_build_routing_ctx_env_override_memory_mode_and_base_url(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMA_MEMORY_MODE", "http")
    monkeypatch.setenv("MEMA_MEMORY_BASE_URL", "http://127.0.0.1:9999")
    cfg = {
        "routing": {"default_user": ["u0"]},
        "pipeline": {},
        "memory": {"mode": "local", "base_url": "http://127.0.0.1:8000"},
    }
    video_path = os.path.join(tmp_path, "vid.mp4")
    ctx = build_routing_ctx(cfg, video_path)
    assert ctx["memory_mode"] == "http"
    assert ctx["memory_base_url"] == "http://127.0.0.1:9999"
