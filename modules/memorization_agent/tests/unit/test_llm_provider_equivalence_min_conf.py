from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class AdapterWithScores:
    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        data = {
            "episodic": [],
            "semantic": [],
            "equivalence": [
                {"tag": "face_1", "character": "Alice", "score": 0.5},
                {"tag": "face_2", "character": "Bob", "score": 0.9},
                ["voice_3", "Charlie"],  # no score → keep by default if threshold=0
            ],
        }
        return json.dumps(data)


def test_equivalence_min_conf_filters_pairs():
    p = M3StyleLLMProvider(adapter=AdapterWithScores())
    # threshold 0.8 → keep Bob(0.9) and voice_3(no score? default 1.0)
    ctx = {"slice": {"frames": []}, "routing_ctx": {"llm_semantic": {"equivalence_min_conf": 0.8}}}
    out = p.generate_structured(ctx)
    eq = out.get("equivalence") or []
    tags = set(t for t, _ in eq)
    assert "face_1" not in tags
    assert "face_2" in tags and "voice_3" in tags

