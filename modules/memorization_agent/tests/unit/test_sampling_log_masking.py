from __future__ import annotations

import json


def test_sampling_logger_masks(tmp_path):
    from modules.memorization_agent.application.sampling_log import SamplingLogger

    p = tmp_path / "log.jsonl"
    # First: enable tag masking only
    logger = SamplingLogger(str(p), sample_rate=1.0, max_bytes=10_000, masking={
        "mask_face_tags": True,
        "mask_voice_tags": True,
        "mask_text": False,
    })
    rec = {
        "text": "hello <face_12> and <voice_3> world",
        "nested": {"s": "ABCDEFGHIJKLMN"},
    }
    logger.log(rec)
    line = p.read_text(encoding="utf-8").strip()
    out = json.loads(line)
    assert "<face_***>" in out["text"] and "<voice_***>" in out["text"]
    # Append with length masking enabled, verify truncation
    logger2 = SamplingLogger(str(p), sample_rate=1.0, max_bytes=10_000, masking={
        "mask_text": True,
        "max_len": 10,
    })
    logger2.log(rec)
    # read last line
    line2 = p.read_text(encoding="utf-8").splitlines()[-1]
    out2 = json.loads(line2)
    assert out2["nested"]["s"].startswith("ABCDEFGHIJ") and out2["nested"]["s"].endswith("…")
