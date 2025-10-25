from __future__ import annotations

"""Prometheus exposition for in-process metrics registry.

Exposes a render_prometheus() and optional FastAPI app if available.
"""

from typing import List
from .metrics import get_metrics


def _escape_label_value(val: str) -> str:
    return val.replace("\\", "\\\\").replace("\n", "\\n").replace('"', '\\"')


def render_prometheus() -> str:
    m = get_metrics()
    lines: List[str] = []
    lines.append("# HELP control_agent_requests_total Total requests")
    lines.append("# TYPE control_agent_requests_total counter")
    for (mode, route, status), count in m.requests.items():
        lines.append(
            f'control_agent_requests_total{{mode="{_escape_label_value(mode)}",route="{_escape_label_value(route)}",status="{_escape_label_value(status)}"}} {count}'
        )
    lines.append("# HELP control_agent_latency_seconds Request latency seconds")
    lines.append("# TYPE control_agent_latency_seconds summary")
    for (mode, status), samples in m.latency_sec.items():
        if not samples:
            continue
        count = len(samples)
        total = sum(samples)
        lines.append(
            f'control_agent_latency_seconds_sum{{mode="{_escape_label_value(mode)}",status="{_escape_label_value(status)}"}} {total}'
        )
        lines.append(
            f'control_agent_latency_seconds_count{{mode="{_escape_label_value(mode)}",status="{_escape_label_value(status)}"}} {count}'
        )
    return "\n".join(lines) + "\n"


try:
    from fastapi import FastAPI
    from fastapi.responses import PlainTextResponse

    app = FastAPI()

    @app.get("/metrics", response_class=PlainTextResponse)
    def metrics_endpoint() -> str:  # pragma: no cover - integration surface
        return render_prometheus()

except Exception:  # pragma: no cover - optional dependency
    app = None  # type: ignore

