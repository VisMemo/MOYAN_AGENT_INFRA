from __future__ import annotations

from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import flatten_text_from_parts


class VGNoTS:
    class N:
        def __init__(self, t: str, text: str):
            self.type = t
            self.metadata = {"contents": [text]}

    def __init__(self):
        # Insert in mixed order; expect stable order by nid tie-breaker
        self.nodes = {
            5: VGNoTS.N("episodic", "E5"),
            3: VGNoTS.N("episodic", "E3"),
            4: VGNoTS.N("episodic", "E4"),
            2: VGNoTS.N("semantic", "S2"),
            1: VGNoTS.N("semantic", "S1"),
        }


class CatchAdapter:
    def __init__(self):
        self.last_user_content = None

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        for m in messages:
            if m.get("role") == "user":
                self.last_user_content = m.get("content")
                break
        # return empty structured ok
        # Avoid provider's fallback second call by returning >=2 semantic facts.
        return "{\"episodic\":[],\"semantic\":[\"ok1\",\"ok2\"],\"equivalence\":[]}"


def test_samples_without_ts_are_stably_sorted_by_nid():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    vg = VGNoTS()
    _ = p.generate_structured({"vg": vg, "slice": {"frames": []}, "routing_ctx": {"llm_semantic": {"attach_frames": 0}}})

    parts = adapter.last_user_content
    content = flatten_text_from_parts(parts if isinstance(parts, list) else ([parts] if parts is not None else []))
    # episodic order should follow nid ascending: 3,4,5
    i3 = content.find("'[episodic] E3'")
    i4 = content.find("'[episodic] E4'")
    i5 = content.find("'[episodic] E5'")
    assert -1 not in (i3, i4, i5)
    assert i3 < i4 < i5
