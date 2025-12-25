from __future__ import annotations

import json

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import flatten_user_text


class CaptureAdapter:
    def __init__(self) -> None:
        self.messages = None

    def generate(self, messages, response_format=None):
        self.messages = messages
        # Avoid fallback second call by returning >=2 semantic facts.
        return json.dumps({"episodic": [], "semantic": ["ok1", "ok2"], "equivalence": []})


class DummyVG:
    def __init__(self) -> None:
        self.nodes = {}
        self.character_mappings = {"auto_char_face_1": ["face_1", "voice_2"]}


def test_llm_prompt_includes_speaker_face_map_and_asr() -> None:
    adapter = CaptureAdapter()
    provider = M3StyleLLMProvider(adapter=adapter)
    ctx = {
        "vg": DummyVG(),
        "asr_memories": [{"text": "hello", "timestamp": 1.2, "voice_id": "2"}],
        "routing_ctx": {"llm_semantic": {"attach_frames": 0, "batch": {"mode": "single"}}},
        "slice": {"frames": []},
    }
    _ = provider.generate_structured(ctx)
    user_text = flatten_user_text(adapter.messages or [])
    assert "[ASR transcripts]" in user_text
    assert "[Speaker Map]" in user_text
    assert "person1 = voice_2" in user_text
    assert "face_1" in user_text
    assert "[person1][00:01-00:01]" in user_text
