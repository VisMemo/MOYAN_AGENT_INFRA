from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import flatten_user_text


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
        # Avoid provider's fallback second call by returning >=2 semantic facts.
        return json.dumps({"episodic": [], "semantic": ["ok1", "ok2"], "equivalence": []})


def test_prompt_profile_strict_json():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    ctx = {"slice": {"frames": ["F"]}, "routing_ctx": {"llm_semantic": {"prompt_profile": "strict_json"}}}
    _ = p.generate_structured(ctx)
    user_text = flatten_user_text([adapter.last_user] if adapter.last_user else [])
    assert "Profile: strict_json" in user_text


def test_prompt_profile_rich_context():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    ctx = {"slice": {"frames": ["F"]}, "routing_ctx": {"llm_semantic": {"prompt_profile": "rich_context"}}}
    _ = p.generate_structured(ctx)
    user_text = flatten_user_text([adapter.last_user] if adapter.last_user else [])
    assert "Profile: rich_context" in user_text


def test_prompt_profile_equivalence_focus():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    ctx = {"slice": {"frames": ["F"]}, "routing_ctx": {"llm_semantic": {"prompt_profile": "equivalence_focus"}}}
    _ = p.generate_structured(ctx)
    user_text = flatten_user_text([adapter.last_user] if adapter.last_user else [])
    assert "Profile: equivalence_focus" in user_text
