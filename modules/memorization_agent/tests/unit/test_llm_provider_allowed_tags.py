from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import flatten_user_text


class FakeVG:
    def __init__(self):
        # Minimal VG: nodes dict with type hints
        class N:  # simple node holder
            def __init__(self, t: str):
                self.type = t

        self.nodes = {1: N("img"), 2: N("voice"), 9: N("img")}


class FakeAdapter:
    def __init__(self, payload: Dict[str, Any]) -> None:
        self.payload = payload

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        # ensure allowed_tags are mentioned in prompt to avoid accidental failure
        assert "allowed_tags" in flatten_user_text(messages)
        return json.dumps(self.payload)


def test_equivalence_pairs_not_in_allowed_tags_are_dropped():
    # VG allows face_1, voice_2, face_9
    vg = FakeVG()
    payload = {
        "episodic": ["ok"],
        "semantic": [],
        "equivalence": [["face_1", "Alice"], ["voice_2", "Bob"], ["face_100", "Charlie"], ["x", "y"]],
    }
    p = M3StyleLLMProvider(adapter=FakeAdapter(payload))
    out = p.generate_structured({"vg": vg, "slice": {"frames": []}, "routing_ctx": {"llm_semantic": {"attach_frames": 0}}})
    # face_100 被过滤，只保留 face_1 / voice_2
    assert out["equivalence"] == [["face_1", "Alice"], ["voice_2", "Bob"]]
