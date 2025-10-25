from __future__ import annotations

import os
import time
from tempfile import TemporaryDirectory

from modules.memorization_agent.application.watcher import FileWatcher


def test_watcher_stability_and_ignore():
    with TemporaryDirectory() as d:
        p1 = os.path.join(d, "a.mp4")
        p2 = os.path.join(d, "b.partial")

        # create files
        with open(p1, "wb") as f:
            f.write(b"hello")
        with open(p2, "wb") as f:
            f.write(b"temp")

        w = FileWatcher([d], patterns=["*.mp4"], ignore=["*.partial"], stability_window_sec=1)
        # inject fake now
        t0 = time.time()
        w._now = lambda: t0  # type: ignore

        # first scan: record size baseline; no emission yet
        tasks = w.scan_once()
        assert tasks == []

        # second scan before window elapsed: still no emission
        w._now = lambda: t0 + 0.5  # type: ignore
        tasks = w.scan_once()
        assert tasks == []

        # third scan after window: emit exactly one task for a.mp4; ignore b.partial
        w._now = lambda: t0 + 2  # type: ignore
        tasks = w.scan_once()
        assert len(tasks) == 1
        assert tasks[0].video_path == p1

        # subsequent scan should dedup (no duplicates)
        tasks = w.scan_once()
        assert tasks == []

