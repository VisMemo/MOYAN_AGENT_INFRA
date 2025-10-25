from __future__ import annotations

from typing import Any, Callable, Dict, List
from threading import RLock

_subs: Dict[str, List[Callable[[Dict[str, Any]], None]]] = {}
_lock = RLock()


def subscribe(event: str, handler: Callable[[Dict[str, Any]], None]) -> None:
    with _lock:
        _subs.setdefault(event, []).append(handler)


def publish(event: str, payload: Dict[str, Any]) -> None:
    # fire-and-forget in current thread (synchronous for tests)
    with _lock:
        handlers = list(_subs.get(event, []))
    for h in handlers:
        try:
            h(payload)
        except Exception:
            # swallow errors to avoid breaking callers
            pass


def clear(event: str | None = None) -> None:
    with _lock:
        if event is None:
            _subs.clear()
        else:
            _subs.pop(event, None)

