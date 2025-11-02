from __future__ import annotations

import os
import base64
from io import BytesIO
from PIL import Image

import types

from modules.memorization_agent.application import pipeline_steps as ps


def _b64_img(color=(90, 120, 10)) -> str:
    img = Image.new("RGB", (32, 24), color)
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def _ctx(n_frames: int, art_dir: str):
    frames = [_b64_img(((i * 23) % 255, (i * 11) % 255, (i * 3) % 255)) for i in range(n_frames)]
    seg = {"index": 0, "start": 0.0, "end": 2.0, "frame_start": 0, "frame_end": n_frames - 1, "frame_count": n_frames}
    return {
        "video_path": "u.mp4",
        "slice": {"frames": frames, "segments": [seg], "sample_fps": float(n_frames) / 2.0},
        "routing_ctx": {"user_id": ["u"], "memory_domain": "g", "run_id": "r"},
        "orchestrator_config": {"artifacts_dir": art_dir},
    }


def test_thumbnail_retention_applies(monkeypatch, tmp_path):
    art = tmp_path / "artifacts"
    os.makedirs(art, exist_ok=True)

    # monkeypatch memorization config to enforce small max_files
    fake_cfg = {"pipeline": {"thumbnails": {"ttl_seconds": None, "max_files": 2, "max_bytes": None}}}
    monkeypatch.setattr(ps, "load_memorization_config", lambda: fake_cfg)

    ctx = _ctx(12, str(art))
    ps.step_vision(ctx)
    # count files under thumbnails
    thumb_dir = os.path.join(str(art), "thumbnails")
    if os.path.exists(thumb_dir):
        files = [f for f in os.listdir(thumb_dir) if os.path.isfile(os.path.join(thumb_dir, f))]
        assert len(files) <= 2

