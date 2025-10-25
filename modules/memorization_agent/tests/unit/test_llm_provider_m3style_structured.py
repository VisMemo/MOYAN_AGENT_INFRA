from __future__ import annotations

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class FakeAdapter:
    def generate(self, messages, response_format=None):
        return '{"episodic": ["Event A", "Event B"], "semantic": ["Prefers tea"], "equivalence": [["face_1","character_A"],["voice_2","character_A"]]}'


class _Node:
    def __init__(self, nid: int, t: str, contents=None, timestamp=None):
        self.id = nid
        self.type = t
        self.embeddings = []
        self.metadata = {}
        if contents is not None:
            self.metadata["contents"] = contents
        if timestamp is not None:
            self.metadata["timestamp"] = timestamp


class _VG:
    def __init__(self):
        self.nodes = {1: _Node(1, "img"), 2: _Node(2, "voice", ["hello"]) , 3: _Node(3, "episodic", ["event"], 1), 4: _Node(4, "semantic", ["note"], 1) }


def test_m3style_structured_output():
    provider = M3StyleLLMProvider(adapter=FakeAdapter())
    ctx = {"vg": _VG(), "slice": {"frames": ["f"]}, "audio": {}}
    out = provider.generate_structured(ctx)
    assert out["episodic"] and out["semantic"] and out["equivalence"]

