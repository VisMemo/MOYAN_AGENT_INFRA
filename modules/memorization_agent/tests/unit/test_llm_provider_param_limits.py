from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import flatten_text_from_parts


class VGMany:
    class N:
        def __init__(self, t: str, text: str, ts: int):
            self.type = t
            self.metadata = {"contents": [text], "timestamp": ts, "clip_id": "c"}

    def __init__(self):
        # 生成 5 条 episodic 与 5 条 semantic
        self.nodes = {i: VGMany.N("episodic", f"E{i}", i) for i in range(1, 6)}
        self.nodes.update({i + 100: VGMany.N("semantic", f"S{i}", i) for i in range(1, 6)})


class CaptureAdapter:
    def __init__(self):
        self.last_user_content = None

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        for m in messages:
            if m.get("role") == "user":
                self.last_user_content = m.get("content")
                break
        # Avoid provider's fallback second call by returning >=2 semantic facts.
        return json.dumps({"episodic": [], "semantic": ["ok1", "ok2"], "equivalence": []})


def test_param_limits_for_samples_and_length():
    adapter = CaptureAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    vg = VGMany()
    ctx = {
        "vg": vg,
        "slice": {"frames": [1]},
        "routing_ctx": {"llm_semantic": {"attach_frames": 0, "max_samples_per_type": 2, "max_text_len": 6}},
    }
    _ = p.generate_structured(ctx)
    parts = list(adapter.last_user_content or [])
    content = flatten_text_from_parts(parts if isinstance(parts, list) else [parts])
    # 仅保留最多 2 条
    assert content.count("episodic clip=") <= 2
    assert content.count("semantic clip=") <= 2
    # 文本被截断（样本里 E1/E2/S1/S2 只有前 6 字符注入）
    assert "E1" in content and "E10" not in content
    assert "S1" in content and "S10" not in content
