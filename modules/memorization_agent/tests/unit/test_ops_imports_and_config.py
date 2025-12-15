from __future__ import annotations

import os
import json
import pytest
from pathlib import Path


def test_processing_config_exists_and_keys(config_dir):
    config_path = config_dir / "processing_config.json"

    assert config_path.exists(), f"Config file not found at {config_path}"

    with open(config_path, "r") as f:
        cfg = json.load(f)

    for k in [
        "face_detection_score_threshold",
        "face_quality_score_threshold",
        "max_faces_per_character",
        "cluster_size",
        "min_duration_for_audio",
        "max_retries",
    ]:
        assert k in cfg, f"Missing key: {k}"


def test_ops_prompts_and_chat_api_import():
    from modules.memorization_agent.ops.prompts import prompt_audio_segmentation
    assert isinstance(prompt_audio_segmentation, str) and len(prompt_audio_segmentation) > 0
    from modules.memorization_agent.ops.chat_api import generate_messages, get_response
    assert callable(generate_messages) and callable(get_response)


def test_import_voice_processing_if_deps_present():
    pytest.importorskip("torch")
    try:
        import torchaudio  # noqa: F401
    except Exception as exc:
        pytest.skip(f"torchaudio not usable in this environment: {exc}")
    import modules.memorization_agent.ops.voice_processing as vp  # noqa: F401
    assert hasattr(vp, "process_voices")
    assert hasattr(vp, "asr_transcribe_with_adapt")


def test_import_face_processing_if_deps_present():
    try:
        insightface = pytest.importorskip("insightface")
    except Exception as exc:  # pragma: no cover
        pytest.skip(f"insightface not usable in this environment: {exc}")
    import modules.memorization_agent.ops.face_processing as fp  # noqa: F401
    assert hasattr(fp, "process_faces")
