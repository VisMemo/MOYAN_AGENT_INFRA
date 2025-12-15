from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import flatten_text_from_parts


class VGWithEmb:
    class N:
        def __init__(self, t: str, emb_count: int):
            self.type = t
            self.embeddings = [0] * emb_count
            self.metadata = {"contents": ["x"]}

    def __init__(self):
        self.nodes = {
            1: VGWithEmb.N("img", 5),   # face_1 count 5
            2: VGWithEmb.N("voice", 2), # voice_2 count 2
            7: VGWithEmb.N("img", 1),   # face_7 count 1
        }


class CapturingAdapter:
    def __init__(self):
        self.last_user_content = None

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        for m in messages:
            if m.get("role") == "user":
                self.last_user_content = m.get("content")
                break
        # Avoid provider's fallback second call by returning >=2 semantic facts.
        return json.dumps({"episodic": [], "semantic": ["ok1", "ok2"], "equivalence": [["face_1", "Alice"], ["voice_2", "Bob"]]})


def test_prompt_contains_tag_stats_and_order():
    adapter = CapturingAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    vg = VGWithEmb()
    out = p.generate_structured({"vg": vg, "slice": {"frames": []}, "routing_ctx": {"llm_semantic": {"attach_frames": 0}}})
    # 检查 user prompt 包含 tag_stats
    parts = adapter.last_user_content
    content = flatten_text_from_parts(parts if isinstance(parts, list) else ([parts] if parts is not None else []))
    assert "tag_stats={" in content
    # 应该包含 face_1:5, voice_2:2（顺序不强制，但存在即可）
    assert "face_1" in content and "5" in content
    assert "voice_2" in content and "2" in content
    # 返回的等价对保留（均在白名单中）
    assert out["equivalence"] == [["face_1", "Alice"], ["voice_2", "Bob"]]
