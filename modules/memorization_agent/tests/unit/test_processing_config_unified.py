from __future__ import annotations

from modules.memorization_agent.application.config import get_processing_config


def test_get_processing_config_unified_source():
    cfg = get_processing_config()
    assert isinstance(cfg, dict)
    # core keys expected from module-local processing_config.json
    assert "max_retries" in cfg
    assert "vg_max_img_embeddings" in cfg or "vg_max_audio_embeddings" in cfg or "img_matching_threshold" in cfg
    # ensure sane types
    if "max_retries" in cfg:
        assert isinstance(cfg["max_retries"], (int, float))

