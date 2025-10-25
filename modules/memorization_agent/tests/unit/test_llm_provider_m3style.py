from __future__ import annotations

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class FakeAdapter:
    def generate(self, messages, response_format=None):
        return '{"facts": ["A fact", "Another fact"]}'


class _Node:
    def __init__(self, t, contents=None):
        self.type = t
        self.embeddings = []
        self.metadata = {"contents": contents or []}


class _VG:
    def __init__(self):
        self.nodes = {1: _Node("img"), 2: _Node("voice", ["hello"]) , 3: _Node("episodic", ["event"]), 4: _Node("semantic", ["note"]) }


def test_m3style_provider_with_fake_adapter():
    provider = M3StyleLLMProvider(adapter=FakeAdapter())
    ctx = {"vg": _VG(), "slice": {"frames": ["f"]}, "audio": {}}
    facts = provider.generate_semantic_memories(ctx)
    assert facts and len(facts) == 2

