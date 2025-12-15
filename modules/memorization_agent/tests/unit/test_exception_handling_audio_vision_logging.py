from __future__ import annotations

import logging
import types
import sys


def test_audio_operator_logs_and_degrades(monkeypatch, caplog):
    from modules.memorization_agent.application import pipeline_steps as ps

    def _get_operator(name: str):
        if name == "audio":
            def _boom(ctx):
                raise RuntimeError("op failed")
            return _boom
        return None

    monkeypatch.setattr(ps, "get_operator", _get_operator)
    caplog.set_level(logging.ERROR)
    ctx = {}
    out = ps.step_audio(ctx)
    assert out == {}
    assert any(rec.msg == "mema.audio.operator.error" for rec in caplog.records)


def test_vision_faces_logs_and_degrades(monkeypatch, caplog):
    # Prepare dummy face_processing to avoid heavy imports
    m = types.SimpleNamespace()
    def _boom(*a, **k):
        raise RuntimeError("faces failed")
    m.process_faces = _boom
    monkeypatch.setitem(sys.modules, "modules.memorization_agent.ops.face_processing", m)

    from modules.memorization_agent.application import pipeline_steps as ps

    caplog.set_level(logging.ERROR)
    ctx = {
        "slice": {"frames_face": ["f1"]},
        "routing_ctx": {},
        # provide a lightweight vg to avoid importing videograph
        "vg": types.SimpleNamespace(nodes={}, segments=[]),
    }
    out = ps.step_vision(ctx)
    assert isinstance(out, dict)
    assert "id2faces" in out
    assert any(rec.msg == "mema.vision.faces.error" for rec in caplog.records)
