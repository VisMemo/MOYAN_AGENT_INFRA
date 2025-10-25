from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Tuple, Callable
import time


@dataclass
class TargetStats:
    events: List[Tuple[float, bool]] = field(default_factory=list)  # (ts, success)
    state: str = "closed"  # closed|open|half_open
    next_probe_ts: float = 0.0


@dataclass
class TargetHealthStore:
    failure_rate_threshold: float = 0.5
    window_sec: float = 60.0
    half_open_after_sec: float = 30.0
    now_fn: Callable[[], float] = time.monotonic
    weight_decay: float = 1.0  # 1.0 means unweighted; 0.8 means recent heavier
    _stats: Dict[str, TargetStats] = field(default_factory=dict)

    def _prune(self, target: str) -> None:
        st = self._stats.setdefault(target, TargetStats())
        cutoff = self.now_fn() - self.window_sec
        st.events = [(ts, ok) for (ts, ok) in st.events if ts >= cutoff]

    def record(self, target: str, success: bool) -> None:
        st = self._stats.setdefault(target, TargetStats())
        st.events.append((self.now_fn(), success))
        self._prune(target)
        # update state transitions on success
        if success:
            # success closes the circuit
            st.state = "closed"
            st.next_probe_ts = 0.0
        else:
            # on failure, potentially open based on failure rate
            self._maybe_open(target)

    def _maybe_open(self, target: str) -> None:
        st = self._stats.setdefault(target, TargetStats())
        events = st.events
        if not events:
            return
        # weighted failure rate
        n = len(events)
        alpha = max(0.0, min(self.weight_decay, 1.0))
        weights = 0.0
        fail_weight = 0.0
        for idx, (_, ok) in enumerate(sorted(events, key=lambda x: x[0])):
            # older events get smaller weight when alpha < 1
            w = (alpha ** (n - 1 - idx)) if alpha < 1.0 else 1.0
            weights += w
            if not ok:
                fail_weight += w
        rate = (fail_weight / weights) if weights > 0 else 0.0
        if rate >= self.failure_rate_threshold and total >= 2:
            st.state = "open"
            st.next_probe_ts = self.now_fn() + self.half_open_after_sec

    def is_open(self, target: str) -> bool:
        st = self._stats.setdefault(target, TargetStats())
        self._prune(target)
        if st.state == "open":
            if self.now_fn() >= st.next_probe_ts:
                # enter half-open state and allow a probe
                st.state = "half_open"
                return False
            return True
        return False

    def on_probe_result(self, target: str, success: bool) -> None:
        # called after a half-open probe
        st = self._stats.setdefault(target, TargetStats())
        if success:
            st.state = "closed"
            st.next_probe_ts = 0.0
        else:
            st.state = "open"
            st.next_probe_ts = self.now_fn() + self.half_open_after_sec


# Global health registry for cross-request reuse
_GLOBAL_HEALTH_STORE: TargetHealthStore | None = None


def get_global_health_store() -> TargetHealthStore:
    global _GLOBAL_HEALTH_STORE
    if _GLOBAL_HEALTH_STORE is None:
        _GLOBAL_HEALTH_STORE = TargetHealthStore()
    return _GLOBAL_HEALTH_STORE
