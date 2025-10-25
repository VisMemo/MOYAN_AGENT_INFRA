from __future__ import annotations

from modules.memorization_agent.application.watcher import FileWatcher


def test_watcher_seen_persist_stability(tmp_path):
    vdir = tmp_path / "videos"
    vdir.mkdir()
    f = vdir / "b.mp4"
    f.write_bytes(b"0" * 5)

    state_file = tmp_path / "state.json"

    # watcher 1 observes file but stability window not met
    w1 = FileWatcher([str(vdir)], patterns=["*.mp4"], stability_window_sec=10, state_file=str(state_file))
    # fix time
    w1._now = lambda: 0.0  # type: ignore[attr-defined]
    tasks = w1.scan_once()
    assert len(tasks) == 0
    # force save (advance time beyond save interval)
    w1._now = lambda: 10.0  # type: ignore[attr-defined]
    w1._maybe_save_state()  # type: ignore[attr-defined]

    # watcher 2 resumes after window elapsed
    w2 = FileWatcher([str(vdir)], patterns=["*.mp4"], stability_window_sec=10, state_file=str(state_file))
    w2._now = lambda: 11.0  # type: ignore[attr-defined]
    tasks2 = w2.scan_once()
    assert len(tasks2) == 1
