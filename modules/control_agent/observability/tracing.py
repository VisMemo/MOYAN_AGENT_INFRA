from __future__ import annotations

"""Minimal trace-id utilities (OTel-friendly shape without external deps)."""

import os
import time


def new_trace_id() -> str:
    # 16 bytes hex
    return os.urandom(16).hex()


def start_span(name: str) -> None:  # pragma: no cover - placeholder compat
    _ = name
    return None
