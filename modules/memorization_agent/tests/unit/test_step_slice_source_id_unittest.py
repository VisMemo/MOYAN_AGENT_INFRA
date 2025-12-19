from __future__ import annotations

import os
import tempfile
import unittest
from unittest.mock import patch

from modules.memorization_agent.application.pipeline_steps import step_slice


class TestStepSliceSourceId(unittest.TestCase):
    def test_source_id_prefers_routing_run_id(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            vp = os.path.join(tmpdir, "foo.mp4")
            with open(vp, "wb") as f:
                f.write(b"")

            frames_clip = [os.path.join(tmpdir, f"clip_{i}.jpg") for i in range(3)]
            frames_face = [os.path.join(tmpdir, f"face_{i}.jpg") for i in range(3)]

            cfg = {
                "pipeline": {
                    "fps": 1.0,
                    "streaming": {"enable_frame_dedup": False, "max_frames_in_memory": 1000},
                }
            }

            with patch(
                "modules.memorization_agent.application.pipeline_steps.load_memorization_config",
                return_value=cfg,
            ), patch(
                "modules.memorization_agent.ops.video_processing.process_video_to_fs",
                return_value={
                    "frames_clip": frames_clip,
                    "frames_face": frames_face,
                    "audio_b64": None,
                    "duration": 10.0,
                },
            ):
                ctx = {
                    "video_path": vp,
                    "meta": {"duration": 10.0},
                    "routing_ctx": {"run_id": "demo-run-1"},
                    "orchestrator_config": {"artifacts_dir": tmpdir},
                }
                out = step_slice(ctx)

            self.assertEqual(out.get("source_id"), "demo-run-1")
            self.assertTrue(all(seg.get("source_id") == "demo-run-1" for seg in out.get("segments") or []))
            self.assertTrue(str((out.get("segments") or [{}])[0].get("segment_id", "")).startswith("demo-run-1#"))

    def test_source_id_falls_back_to_basename(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            vp = os.path.join(tmpdir, "foo.mp4")
            with open(vp, "wb") as f:
                f.write(b"")

            frames_clip = [os.path.join(tmpdir, "clip_0.jpg")]
            frames_face = [os.path.join(tmpdir, "face_0.jpg")]

            cfg = {
                "pipeline": {
                    "fps": 1.0,
                    "streaming": {"enable_frame_dedup": False, "max_frames_in_memory": 1000},
                }
            }

            with patch(
                "modules.memorization_agent.application.pipeline_steps.load_memorization_config",
                return_value=cfg,
            ), patch(
                "modules.memorization_agent.ops.video_processing.process_video_to_fs",
                return_value={
                    "frames_clip": frames_clip,
                    "frames_face": frames_face,
                    "audio_b64": None,
                    "duration": 1.0,
                },
            ):
                ctx = {
                    "video_path": vp,
                    "meta": {"duration": 1.0},
                    "routing_ctx": {},
                    "orchestrator_config": {"artifacts_dir": tmpdir},
                }
                out = step_slice(ctx)

            self.assertEqual(out.get("source_id"), "foo.mp4")


if __name__ == "__main__":
    unittest.main()

