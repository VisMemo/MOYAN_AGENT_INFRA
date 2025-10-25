from __future__ import annotations

from modules.memorization_agent.application.config import get_processing_config


def test_processing_config_contains_slice_duration():
    cfg = get_processing_config()
    assert isinstance(cfg, dict)
    assert "slice_duration" in cfg
    assert float(cfg["slice_duration"]) > 0.0

