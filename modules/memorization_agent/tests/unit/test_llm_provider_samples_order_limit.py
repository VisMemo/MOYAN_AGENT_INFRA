from __future__ import annotations

import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import flatten_text_from_parts


class VGOrder:
    class N:
        def __init__(self, t: str, text: str, ts: int | None = None, clip: str | None = None):
            self.type = t
            self.metadata = {"contents": [text]}
            if ts is not None:
                self.metadata["timestamp"] = ts
            if clip is not None:
                self.metadata["clip_id"] = clip

    def __init__(self):
        # 插入顺序与时间戳顺序不同，用于验证排序
        self.nodes = {
            10: VGOrder.N("episodic", "C", ts=30, clip="c2"),
            11: VGOrder.N("episodic", "A", ts=10, clip="c1"),
            12: VGOrder.N("episodic", "B", ts=20, clip="c1"),
            20: VGOrder.N("semantic", "S3", ts=300, clip="c2"),
            21: VGOrder.N("semantic", "S1", ts=100, clip="c1"),
            22: VGOrder.N("semantic", "S2", ts=200, clip="c1"),
            30: VGOrder.N("img", "face"),
        }


class CatchAdapter:
    def __init__(self):
        self.last_user_content = None

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        for m in messages:
            if m.get("role") == "user":
                self.last_user_content = m.get("content")
                break
        # Avoid provider's fallback second call by returning >=2 semantic facts.
        return json.dumps({"episodic": [], "semantic": ["ok1", "ok2"], "equivalence": []})


def test_samples_are_time_sorted_and_limited():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    vg = VGOrder()
    _ = p.generate_structured({"vg": vg, "slice": {"frames": []}, "routing_ctx": {"llm_semantic": {"attach_frames": 0}}})

    parts = adapter.last_user_content
    content = flatten_text_from_parts(parts if isinstance(parts, list) else ([parts] if parts is not None else []))
    # 仅保留最多 3 条（统计关键词出现次数）
    assert content.count("episodic clip=") <= 3
    assert content.count("semantic clip=") <= 3

    # 验证按时间戳排序（A@10, B@20, C@30）且包含 clip 标识（通过位置索引比较）
    a = content.find("'[episodic clip=c1 t=10] A'")
    b = content.find("'[episodic clip=c1 t=20] B'")
    c = content.find("'[episodic clip=c2 t=30] C'")
    assert -1 not in (a, b, c)
    assert a < b < c

    # semantic: S1@100, S2@200, S3@300
    s1 = content.find("'[semantic clip=c1 t=100] S1'")
    s2 = content.find("'[semantic clip=c1 t=200] S2'")
    s3 = content.find("'[semantic clip=c2 t=300] S3'")
    assert -1 not in (s1, s2, s3)
    assert s1 < s2 < s3
