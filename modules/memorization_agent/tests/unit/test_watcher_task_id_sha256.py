from __future__ import annotations

import os
import tempfile

from modules.memorization_agent.application.watcher import FileWatcher


def test_watcher_task_id_is_sha256_like():
    with tempfile.TemporaryDirectory() as d:
        f = os.path.join(d, "a.mp4")
        with open(f, "wb") as fp:
            fp.write(b"data")
        w = FileWatcher([d], patterns=["*.mp4"], stability_window_sec=0)
        tasks = w.scan_once()
        assert len(tasks) == 1
        tid = tasks[0].task_id
        assert isinstance(tid, str)
        assert len(tid) == 64  # sha256 hex length
        # hexadecimal characters only
        int(tid, 16)

