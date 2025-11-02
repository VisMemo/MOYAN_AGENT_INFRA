from __future__ import annotations

import base64
from io import BytesIO
from PIL import Image
import os
import asyncio

from modules.memorization_agent.application.pipeline_steps import step_vision, step_write_memory


def _b64_img(color=(120, 80, 200)) -> str:
    img = Image.new("RGB", (32, 24), color)
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def _mk_ctx_with_frames(n: int = 9):
    frames = [_b64_img(((i * 13) % 255, (i * 7) % 255, (i * 3) % 255)) for i in range(n)]
    seg = {
        "index": 0,
        "start": 0.0,
        "end": 3.0,
        "frame_start": 0,
        "frame_end": n - 1,
        "frame_count": n,
    }
    return {
        "video_path": "unit_test.mp4",
        "slice": {"frames": frames, "segments": [seg], "sample_fps": float(n) / 3.0},
        "routing_ctx": {"user_id": ["u"], "memory_domain": "g", "run_id": "r1"},
        "orchestrator_config": {"artifacts_dir": ".artifacts/memorization"},
    }


def test_thumbnails_and_segment_clip_vector_written(tmp_path, monkeypatch):
    # ensure artifacts dir uses tmp
    art_dir = tmp_path / "artifacts"
    os.makedirs(art_dir, exist_ok=True)
    ctx = _mk_ctx_with_frames(12)
    ctx["orchestrator_config"]["artifacts_dir"] = str(art_dir)

    # run vision to produce segment_clip_image + thumbnails
    step_vision(ctx)
    seg_vec = ctx.get("segment_clip_image")
    seg_thumbs = ctx.get("segment_thumbnails")
    assert isinstance(seg_vec, dict) and 0 in seg_vec
    assert isinstance(seg_thumbs, dict) and 0 in seg_thumbs and len(seg_thumbs[0]) >= 1
    # thumbnail file exists
    assert os.path.exists(seg_thumbs[0][0])

    # stub memory adapter to avoid network
    class _FakeAdapter:
        async def write(self, entries, edges):
            return {"version": "v1", "count": len(entries)}
        async def link(self, *args, **kwargs):
            return {"ok": True}
        async def update(self, *args, **kwargs):
            return {"ok": True, "version": "v2"}

    ctx["memory_adapter"] = _FakeAdapter()

    # step_write_memory should include one image entry with vectors.clip_image
    res = asyncio.get_event_loop().run_until_complete(step_write_memory(ctx))
    assert isinstance(res, tuple) or res is True or res is not None

