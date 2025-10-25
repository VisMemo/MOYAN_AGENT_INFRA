from __future__ import annotations

from modules.memorization_agent.application.metrics import inc, observe, metrics_text


def test_metrics_export_text():
    inc("mema_step_success_total", labels={"step": "probe"})
    observe("mema_step_latency_ms", 12, labels={"step": "probe"})
    text = metrics_text()
    assert "mema_step_success_total{step=\"probe\"}" in text
    assert "mema_step_latency_ms_sum" in text

