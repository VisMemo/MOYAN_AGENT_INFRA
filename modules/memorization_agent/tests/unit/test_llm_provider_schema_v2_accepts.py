from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class DummyV2Adapter:
    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        # include version/schema_version fields; use upper-case tag to test normalization
        data = {
            "version": "v2",
            "schema_version": "v2",
            "episodic": ["e1"],
            "semantic": ["s1", "s2"],
            "equivalence": [["FACE_1", "Alice"]],
        }
        return json.dumps(data)


def test_structured_v2_schema_is_accepted_and_normalized():
    p = M3StyleLLMProvider(adapter=DummyV2Adapter())
    out = p.generate_structured({"vg": None, "slice": {"frames": []}})
    assert out.get("episodic") == ["e1"]
    assert out.get("semantic") == ["s1", "s2"]
    eq = out.get("equivalence")
    assert isinstance(eq, list) and len(eq) == 1
    # tag normalized to lowercase
    assert eq[0][0] == "face_1"
    assert eq[0][1] == "Alice"

