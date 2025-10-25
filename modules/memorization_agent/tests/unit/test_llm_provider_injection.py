from __future__ import annotations

from modules.memorization_agent.application.llm_provider import LLMProvider
from modules.memorization_agent.application import pipeline_steps as steps


class FakeLLM(LLMProvider):
    def generate_semantic_memories(self, ctx):
        return ["Alice prefers sci-fi movies", "Meeting took place in office"]


def test_semantic_enhance_injection():
    ctx = {
        "routing_ctx": {"enable_llm_semantic": True},
        "slice": {"frames": ["f1", "f2"]},
        "llm_provider": FakeLLM(),
    }
    out = steps.step_semantic_enhance(ctx)
    assert out.get("semantic_enhance") is True
    facts = ctx.get("semantic_memories")
    assert isinstance(facts, list) and len(facts) == 2

