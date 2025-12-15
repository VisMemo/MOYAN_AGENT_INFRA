from __future__ import annotations

import types
import sys
import pytest


def test_step_slice_raises_slicing_error_on_double_failure(monkeypatch):
    # Prepare a dummy ops.video_processing module where both paths fail
    m = types.SimpleNamespace()

    def _fail_fs(*args, **kwargs):
        raise RuntimeError("fs path failed")

    def _fail_clip(*args, **kwargs):
        raise RuntimeError("clip path failed")

    m.process_video_to_fs = _fail_fs
    m.process_video_clip = _fail_clip

    monkeypatch.setitem(sys.modules, "modules.memorization_agent.ops.video_processing", m)

    from modules.memorization_agent.application.pipeline_steps import step_slice
    from modules.memorization_agent.application.errors import SlicingError

    ctx = {
        "video_path": "dummy.mp4",
        "orchestrator_config": {"artifacts_dir": ".artifacts/test"},
        "routing_ctx": {"fps": 1},
    }

    with pytest.raises(SlicingError):
        step_slice(ctx)
