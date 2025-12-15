from __future__ import annotations

import base64
import io
from typing import Any, Dict, Tuple

from PIL import Image  # type: ignore

from modules.memorization_agent.application import pipeline_steps


def _mk_b64_img(color: Tuple[int, int, int]) -> str:
    img = Image.new("RGB", (8, 8), color)
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def test_step_slice_applies_dedup_and_cap(monkeypatch):
    # fabricate many frames with repeated colors to trigger dedup
    frames = []
    for i in range(50):
        frames.append(_mk_b64_img((255, 0, 0)))
    for i in range(50):
        frames.append(_mk_b64_img((0, 255, 0)))
    for i in range(50):
        frames.append(_mk_b64_img((0, 0, 255)))

    audio_b64 = base64.b64encode(b"WAV").decode("utf-8")
    video_b64 = base64.b64encode(b"MP4").decode("utf-8")

    def fake_process_video_clip(vp: str, fps: float):  # type: ignore[no-redef]
        return video_b64.encode("utf-8"), frames, audio_b64.encode("utf-8")

    from modules.memorization_agent.ops import video_processing as vpmod
    monkeypatch.setattr(vpmod, "process_video_clip", fake_process_video_clip)
    # 本测试验证“开启开关后 dedup/cap 生效”，不绑定产品默认配置。
    monkeypatch.setattr(
        pipeline_steps,
        "load_memorization_config",
        lambda: {
            "pipeline": {
                "streaming": {
                    "enable_frame_dedup": True,
                    "max_frames_in_memory": 50,
                    "similarity_threshold": 5,
                    "drop_video_b64": True,
                }
            }
        },
    )

    ctx: Dict[str, Any] = {
        "video_path": "dummy.mp4",
        "routing_ctx": {"fps": 1.0},
        "meta": {"duration": 150.0},
    }
    out = pipeline_steps.step_slice(ctx)
    assert out["frames"]
    # dedup: expect << 150 frames (three colors collapse)
    assert len(out["frames"]) < 150
    # drop video_b64 by default
    assert out["video_b64"] in (b"", "")
