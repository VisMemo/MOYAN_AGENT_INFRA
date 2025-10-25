from __future__ import annotations

from typing import Any, Dict

from modules.memorization_agent.application.operators import register_operator, clear_operators
from modules.memorization_agent.application import pipeline_steps as steps


def test_vision_operator_plugin_invoked_and_overrides_default():
    def fake_vision(ctx: Dict[str, Any]) -> Dict[str, Any]:
        ctx["_plugin_vision_called"] = True
        return {"plugin_used": True}

    register_operator("vision", fake_vision)
    try:
        ctx: Dict[str, Any] = {"slice": {"frames": ["A", "B"]}}
        out = steps.step_vision(ctx)
        assert out.get("plugin_used") is True
        assert ctx.get("_plugin_vision_called") is True
    finally:
        clear_operators()


def test_audio_operator_plugin_invoked_and_overrides_default():
    def fake_audio(ctx: Dict[str, Any]) -> Dict[str, Any]:
        ctx["_plugin_audio_called"] = True
        return {"plugin_used": True}

    register_operator("audio", fake_audio)
    try:
        ctx: Dict[str, Any] = {"slice": {"audio_b64": b"X"}, "routing_ctx": {"enable_diarization": True}}
        out = steps.step_audio(ctx)
        assert out.get("plugin_used") is True
        assert ctx.get("_plugin_audio_called") is True
    finally:
        clear_operators()

