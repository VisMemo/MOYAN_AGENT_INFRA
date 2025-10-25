from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

import pytest

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class FakeAdapter:
    def __init__(self, payload: Dict[str, Any]) -> None:
        self.payload = payload

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        return json.dumps(self.payload)


def test_m3style_provider_validate_structured_normalizes_and_filters():
    payload = {
        "episodic": ["  A happens  ", "", "B happens"],
        "semantic": ["  Person X likes pizza  ", 123, ""],
        "equivalence": [["FACE_10", "Alice"], ["character_Bob", "voice_2"], ["bad", "pair"], ["voice_3", " "]],
        "extra": "ignored",
    }
    prov = M3StyleLLMProvider(adapter=FakeAdapter(payload))
    out = prov.generate_structured({})
    assert out["episodic"] == ["A happens", "B happens"]
    assert out["semantic"] == ["Person X likes pizza"]
    # only valid pairs remain; order normalized to [tag, character]
    assert out["equivalence"] == [["face_10", "Alice"], ["voice_2", "character_Bob"]]


def test_m3style_provider_structured_limits_lengths():
    payload = {
        "episodic": [f"e{i}" for i in range(20)],
        "semantic": [f"s{i}" for i in range(40)],
        "equivalence": [["face_1", f"c{i}"] for i in range(100)],
    }
    prov = M3StyleLLMProvider(adapter=FakeAdapter(payload))
    out = prov.generate_structured({})
    assert len(out["episodic"]) <= 8
    assert len(out["semantic"]) <= 12
    assert len(out["equivalence"]) <= 16

