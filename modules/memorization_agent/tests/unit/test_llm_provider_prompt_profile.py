from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class CatchAdapter:
    def __init__(self) -> None:
        self.last_sys: Dict[str, Any] | None = None
        self.last_user: Dict[str, Any] | None = None

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        for m in messages:
            if m.get("role") == "system":
                self.last_sys = m
            if m.get("role") == "user":
                self.last_user = m
        return json.dumps({"episodic": [], "semantic": [], "equivalence": []})


def test_prompt_profile_strict_json():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    ctx = {"slice": {"frames": ["F"]}, "routing_ctx": {"llm_semantic": {"prompt_profile": "strict_json"}}}
    _ = p.generate_structured(ctx)
    sys = (adapter.last_sys or {}).get("content") or ""
    assert "Profile: strict_json" in sys


def test_prompt_profile_rich_context():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    ctx = {"slice": {"frames": ["F"]}, "routing_ctx": {"llm_semantic": {"prompt_profile": "rich_context"}}}
    _ = p.generate_structured(ctx)
    sys = (adapter.last_sys or {}).get("content") or ""
    assert "Profile: rich_context" in sys


def test_prompt_profile_equivalence_focus():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    ctx = {"slice": {"frames": ["F"]}, "routing_ctx": {"llm_semantic": {"prompt_profile": "equivalence_focus"}}}
    _ = p.generate_structured(ctx)
    sys = (adapter.last_sys or {}).get("content") or ""
    assert "Profile: equivalence_focus" in sys
