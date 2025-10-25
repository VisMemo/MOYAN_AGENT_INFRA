from __future__ import annotations

import yaml
from pathlib import Path


def load_mem_config() -> dict:
    cfg_path = Path(__file__).resolve().parents[1] / "config" / "memorization.config.yaml"
    with cfg_path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


class FakeLLMProvider:
    """Minimal provider that simulates LLM scene description output.

    It returns a structured result compatible with step_semantic_enhance()
    consumption when provider exposes generate_structured().
    """

    def generate_structured(self, ctx):  # noqa: D401
        return {
            "episodic": [],
            "semantic": [
                "living room with tv and sofa",
                "three women on couch, holding remote",
            ],
            "equivalence": [],
        }


def test_llm_scene_description_config_opened():
    cfg = load_mem_config()
    llm = ((cfg.get("pipeline") or {}).get("llm_semantic") or {})
    assert llm.get("enable") is True, "llm_semantic.enable should be True"
    assert int(llm.get("attach_frames", 0)) >= 1, "attach_frames should be >=1 to enable scene description"
    assert str(llm.get("prompt_profile", "")).lower() == "rich_context", "prompt_profile should be rich_context"


def test_step_semantic_enhance_path_works_with_fake_provider():
    from modules.memorization_agent.application import pipeline_steps as steps

    # minimal ctx with frames to simulate clip context
    ctx = {
        "slice": {"frames": [b"f1", b"f2"]},
        "routing_ctx": {"enable_llm_semantic": True, "llm_provider_name": "default"},
        "llm_provider": FakeLLMProvider(),
    }
    out = steps.step_semantic_enhance(ctx)
    assert out.get("semantic_enhance") is True
    assert ctx.get("semantic_memories"), "semantic_memories should be non-empty when provider returns facts"
    assert out.get("semantic_count", 0) >= 1
