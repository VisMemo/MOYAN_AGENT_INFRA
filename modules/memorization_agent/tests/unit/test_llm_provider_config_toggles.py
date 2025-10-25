from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class CatchAdapter:
    def __init__(self):
        self.last_user: Dict[str, Any] | None = None

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        self.last_user = next((m for m in messages if m.get("role") == "user"), None)
        return json.dumps({"episodic": [], "semantic": [], "equivalence": []})


def test_attach_frames_configured_over_env():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    frames = ["F1", "F2", "F3", "F4", "F5"]
    ctx = {"slice": {"frames": frames}, "routing_ctx": {"llm_semantic": {"attach_frames": 3}}}
    _ = p.generate_structured(ctx)
    media = (adapter.last_user or {}).get("media") or []
    assert len(media) == 3


def test_include_samples_and_tag_summaries_toggles():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)

    # disable both samples and tag summaries and allowed tags
    ctx = {"slice": {"frames": ["F1"]}, "routing_ctx": {"llm_semantic": {"include_samples": False, "include_tag_summaries": False, "include_allowed_tags": False}}}
    _ = p.generate_structured(ctx)
    content = (adapter.last_user or {}).get("content") or ""
    assert "episodic_samples=" not in content and "semantic_samples=" not in content
    assert "tag_summaries=" not in content
    assert "allowed_tags=" not in content

