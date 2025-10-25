from __future__ import annotations

"""
File watcher interface and minimal placeholder implementation.

Responsibilities:
- Watch configured paths/patterns with ignore rules
- Apply stability window (file size unchanged for N seconds)
- Deduplicate events (by filename/hash/mtime)
- Emit task descriptors to orchestrator
"""

from dataclasses import dataclass
from typing import Callable, List, Optional, Dict, Tuple
import os
import time
import fnmatch
import hashlib
from collections import deque


@dataclass(frozen=True)
class WatchTask:
    video_path: str
    task_id: str
    size_bytes: int
    mtime: float


class FileWatcher:
    def __init__(
        self,
        paths: List[str],
        *,
        patterns: Optional[List[str]] = None,
        ignore: Optional[List[str]] = None,
        stability_window_sec: int = 5,
        dedup_cache_size: int = 1000,
        state_file: str | None = None,
        state_save_interval_sec: int = 5,
    ) -> None:
        self.paths = list(paths)
        self.patterns = list(patterns or [])
        self.ignore = list(ignore or [])
        self.stability_window_sec = int(stability_window_sec)
        self.dedup_cache_size = int(dedup_cache_size)
        # internal state
        self._seen: Dict[str, Tuple[int, float, float]] = {}
        # path -> (size_bytes, mtime, first_seen_ts_when_this_size)
        self._emitted = deque(maxlen=max(1, self.dedup_cache_size))
        # overridable time source for tests
        self._now: Callable[[], float] = time.time
        # persistence
        self._state_file = state_file
        self._state_save_interval_sec = int(state_save_interval_sec)
        self._last_state_save_ts = 0.0
        if self._state_file:
            self._load_state()

    def _match(self, name: str) -> bool:
        if any(fnmatch.fnmatch(name, pat) for pat in self.ignore):
            return False
        if not self.patterns:
            return True
        return any(fnmatch.fnmatch(name, pat) for pat in self.patterns)

    def _stat(self, path: str) -> Optional[Tuple[int, float]]:
        try:
            st = os.stat(path)
            return int(st.st_size), float(st.st_mtime)
        except Exception:
            return None

    def _task_id(self, path: str, size: int, mtime: float) -> str:
        # Use SHA256 to minimize collision risk; include inode if available for extra entropy.
        try:
            st = os.stat(path)
            inode = getattr(st, "st_ino", 0)
        except Exception:
            inode = 0
        payload = f"{path}|{size}|{mtime}|{inode}".encode("utf-8")
        return hashlib.sha256(payload).hexdigest()

    def scan_once(self) -> List[WatchTask]:
        """Scan filesystem and return tasks that are stable and not yet emitted.

        Stability rule: size unchanged for at least stability_window_sec seconds.
        """
        now = self._now()
        tasks: List[WatchTask] = []
        for root in self.paths:
            try:
                for dirpath, _, filenames in os.walk(root):
                    for fname in filenames:
                        if not self._match(fname):
                            continue
                        fpath = os.path.join(dirpath, fname)
                        st = self._stat(fpath)
                        if st is None:
                            continue
                        size, mtime = st
                        prev = self._seen.get(fpath)
                        if prev is None or prev[0] != size:
                            # first time or size changed → reset first_seen_ts for this size
                            self._seen[fpath] = (size, mtime, now)
                            # stability_window_sec <= 0 means emit immediately
                            if self.stability_window_sec <= 0:
                                tid = self._task_id(fpath, size, mtime)
                                if tid not in self._emitted:
                                    self._emitted.append(tid)
                                    tasks.append(WatchTask(video_path=fpath, task_id=tid, size_bytes=size, mtime=mtime))
                                    self._maybe_save_state()
                            continue
                        # size unchanged; check window
                        first_seen_ts = prev[2]
                        if (now - first_seen_ts) < self.stability_window_sec:
                            continue
                        # stable → emit if not deduped
                        tid = self._task_id(fpath, size, mtime)
                        if tid in self._emitted:
                            continue
                        self._emitted.append(tid)
                        tasks.append(WatchTask(video_path=fpath, task_id=tid, size_bytes=size, mtime=mtime))
                        self._maybe_save_state()
            except Exception:
                continue
        return tasks

    def run(self, on_task: Callable[[WatchTask], bool | None]) -> None:
        """Blocking watch loop.
        Simple polling implementation over scan_once().
        """
        poll_interval = max(1, int(self.stability_window_sec / 2))
        while True:
            for t in self.scan_once():
                try:
                    accepted = on_task(t)
                    if accepted is False:
                        # backpressure: brief sleep and retry later
                        time.sleep(0.2)
                        # push back into seen map so it can be reconsidered soon
                        # no-op here; next scan_once will pick it up as stable
                except Exception:
                    # swallow and continue
                    pass
            time.sleep(poll_interval)

    # ---- persistence helpers ----
    def _load_state(self) -> None:
        try:
            import json, os
            if not self._state_file:
                return
            if os.path.exists(self._state_file):
                with open(self._state_file, "r", encoding="utf-8") as f:
                    data = json.load(f)
                for tid in data.get("emitted_ids", []) or []:
                    if tid not in self._emitted:
                        self._emitted.append(tid)
                # restore seen window to preserve stability across restarts
                for rec in data.get("seen", []) or []:
                    try:
                        path, size, mtime, first_seen = rec
                        self._seen[str(path)] = (int(size), float(mtime), float(first_seen))
                    except Exception:
                        pass
        except Exception:
            # ignore
            pass

    def _maybe_save_state(self) -> None:
        if not self._state_file:
            return
        now = self._now()
        if (now - self._last_state_save_ts) < max(1, self._state_save_interval_sec):
            return
        try:
            import json, os
            os.makedirs(os.path.dirname(self._state_file) or ".", exist_ok=True)
            with open(self._state_file, "w", encoding="utf-8") as f:
                data = {
                    "emitted_ids": list(self._emitted),
                    "seen": [
                        [p, s, m, fs]
                        for p, (s, m, fs) in self._seen.items()
                    ],
                }
                json.dump(data, f)
            self._last_state_save_ts = now
        except Exception:
            pass
