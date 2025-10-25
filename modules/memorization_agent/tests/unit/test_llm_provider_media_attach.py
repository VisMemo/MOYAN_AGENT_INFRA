from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class DummyAdapter:
    def __init__(self):
        self.last_messages: List[Dict[str, Any]] = []

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        self.last_messages = messages
        return json.dumps({"episodic": [], "semantic": [], "equivalence": []})


def test_media_attachments_injected_when_enabled():
    prov = M3StyleLLMProvider(adapter=DummyAdapter())
    frames = ["BASE64_A", "BASE64_B"]
    out = prov.generate_structured({"vg": None, "slice": {"frames": frames}})
    # inspect last messages in adapter
    msgs = prov._adapter.last_messages  # type: ignore[attr-defined]
    # find user message
    user = [m for m in msgs if m.get("role") == "user"][0]
    media = user.get("media") or []
    assert len(media) == 2
    assert all(m.get("type") == "image" and str(m.get("data_url")).startswith("data:image/jpeg;base64,") for m in media)
