from __future__ import annotations

from modules.memorization_agent.ops.videograph import VideoGraph, processing_config


def test_videograph_uses_processing_config_defaults(monkeypatch):
    monkeypatch.setitem(processing_config, "vg_max_img_embeddings", 12)
    monkeypatch.setitem(processing_config, "vg_max_audio_embeddings", 30)
    monkeypatch.setitem(processing_config, "img_matching_threshold", 0.25)
    monkeypatch.setitem(processing_config, "audio_matching_threshold", 0.55)

    vg = VideoGraph()
    assert vg.max_img_embeddings == 12
    assert vg.max_audio_embeddings == 30
    assert abs(vg.img_matching_threshold - 0.25) < 1e-6
    assert abs(vg.audio_matching_threshold - 0.55) < 1e-6

