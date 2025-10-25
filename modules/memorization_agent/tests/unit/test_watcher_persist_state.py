from __future__ import annotations

import os
import time
from modules.memorization_agent.application.watcher import FileWatcher


def test_watcher_persist_state(tmp_path):
    # Create a temp video file
    vdir = tmp_path / "videos"
    vdir.mkdir()
    f = vdir / "a.mp4"
    f.write_bytes(b"0" * 10)

    state_file = tmp_path / "state.json"

    # First watcher scans and emits
    w1 = FileWatcher([str(vdir)], patterns=["*.mp4"], stability_window_sec=0, state_file=str(state_file))
    tasks = w1.scan_once()
    assert len(tasks) == 1
    # Second watcher loads state and should not emit same file again
    w2 = FileWatcher([str(vdir)], patterns=["*.mp4"], stability_window_sec=0, state_file=str(state_file))
    tasks2 = w2.scan_once()
    assert len(tasks2) == 0

