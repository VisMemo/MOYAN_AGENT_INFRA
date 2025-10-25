from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class NoImageAdapter:
    def __init__(self):
        self.calls = 0

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        self.calls += 1
        # if media present in user message, simulate model not supporting images
        user = next((m for m in messages if m.get("role") == "user"), {})
        if user.get("media"):
            raise RuntimeError("image_not_supported")
        return json.dumps({"episodic": [], "semantic": ["ok"], "equivalence": []})


def test_provider_fallbacks_without_media_when_adapter_raises():
    p = M3StyleLLMProvider(adapter=NoImageAdapter())
    out = p.generate_structured({"vg": None, "slice": {"frames": ["A", "B"]}})
    # should succeed after retry without media
    assert out.get("semantic") == ["ok"]

