from __future__ import annotations

import base64
import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import count_user_images, get_user_content_parts


class DummyAdapter:
    def __init__(self):
        self.last_messages: List[Dict[str, Any]] = []

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        self.last_messages = messages
        return json.dumps({"episodic": [], "semantic": [], "equivalence": []})


def test_media_attachments_injected_when_enabled():
    prov = M3StyleLLMProvider(adapter=DummyAdapter())
    b64_a = base64.b64encode(b"a" * 64).decode("ascii")
    b64_b = base64.b64encode(b"b" * 64).decode("ascii")
    frames = [f"data:image/jpeg;base64,{b64_a}", f"data:image/jpeg;base64,{b64_b}"]
    _ = prov.generate_structured({"vg": None, "slice": {"frames": frames}})
    # inspect last messages in adapter
    msgs = prov._adapter.last_messages  # type: ignore[attr-defined]
    assert count_user_images(msgs) == 2
    parts = get_user_content_parts(msgs)
    urls = [p.get("image_url", {}).get("url") for p in parts if isinstance(p, dict) and p.get("type") == "image_url"]
    assert len(urls) == 2
    assert all(isinstance(u, str) and u.startswith("data:image/jpeg;base64,") for u in urls)
