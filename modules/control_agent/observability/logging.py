from __future__ import annotations

"""Very small structured log buffer for tests and local dev."""

from typing import Any, Dict, List
from dataclasses import dataclass, field
import time


@dataclass
class _LogBuffer:
    entries: List[Dict[str, Any]] = field(default_factory=list)

    def reset(self) -> None:
        self.entries.clear()

    def add(self, level: str, event: str, **fields: Any) -> None:
        payload = {"ts": time.time(), "level": level, "event": event}
        payload.update(fields)
        self.entries.append(payload)


_BUF = _LogBuffer()


def get_log_buffer() -> _LogBuffer:
    return _BUF


def log_event(event: str, **fields: Any) -> None:
    _BUF.add("INFO", event, **fields)


def log_error_event(event: str, **fields: Any) -> None:
    _BUF.add("ERROR", event, **fields)


def log_info(msg: str, **kwargs: Any) -> None:  # pragma: no cover - compat
    _BUF.add("INFO", "log.info", message=msg, **kwargs)


def log_error(msg: str, **kwargs: Any) -> None:  # pragma: no cover - compat
    _BUF.add("ERROR", "log.error", message=msg, **kwargs)
