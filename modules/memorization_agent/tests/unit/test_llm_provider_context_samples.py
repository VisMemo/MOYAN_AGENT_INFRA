from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class FakeVG:
    class N:
        def __init__(self, t: str, contents: List[str], ts: int | None = None):
            self.type = t
            self.metadata = {"contents": contents}
            if ts is not None:
                self.metadata["timestamp"] = ts

    def __init__(self):
        self.nodes = {
            1: FakeVG.N("episodic", ["Alice enters room"], ts=10),
            2: FakeVG.N("semantic", ["Alice likes pizza"], ts=12),
            3: FakeVG.N("img", ["face"]),
        }


class DummyAdapter:
    def __init__(self):
        pass

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        # Assert samples are present in the user message content
        user_msgs = [m for m in messages if m.get("role") == "user"]
        assert user_msgs, "user message missing"
        content = user_msgs[0].get("content") or ""
        assert "Alice enters room" in content
        assert "Alice likes pizza" in content
        # Return minimal valid JSON
        return json.dumps({"episodic": ["A happens"], "semantic": ["B true"], "equivalence": []})


def test_context_samples_injected_into_prompt():
    prov = M3StyleLLMProvider(adapter=DummyAdapter())
    out = prov.generate_structured({"vg": FakeVG(), "slice": {"frames": [1]}})
    assert "episodic" in out and "semantic" in out

