from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import flatten_text_from_parts


class VGNoise:
    class N:
        def __init__(self, t: str, text: str, ts: int | None = None):
            self.type = t
            self.metadata = {"contents": [text]}
            if ts is not None:
                self.metadata["timestamp"] = ts

    def __init__(self):
        noisy = "Hello\n\tWorld !!!!!!" + (" x" * 200)
        self.nodes = {1: VGNoise.N("episodic", noisy, ts=1)}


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


def test_denoise_and_truncate_in_prompt():
    adapter = CaptureAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    vg = VGNoise()
    _ = p.generate_structured({"vg": vg, "slice": {"frames": []}, "routing_ctx": {"llm_semantic": {"attach_frames": 0}}})
    parts = adapter.last_user_content
    content = flatten_text_from_parts(parts if isinstance(parts, list) else ([parts] if parts is not None else []))
    # 仅检查样本片段中不包含换行/制表符与过长重复
    start = content.find("episodic_samples=")
    assert start != -1
    end = content.find("]", start)
    assert end != -1
    seg = content[start:end]
    assert "\n" not in seg and "\t" not in seg
    assert (" x" * 50) not in seg
    # 提示整体长度也应合理（不超过硬阈值）
    assert len(content) < 4000
