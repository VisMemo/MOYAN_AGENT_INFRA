from __future__ import annotations

import base64
import json
from typing import Any, Dict, List, Optional

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.tests.llm_testkit import count_user_images, flatten_user_text


class CatchAdapter:
    def __init__(self):
        self.last_user: Dict[str, Any] | None = None

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        self.last_user = next((m for m in messages if m.get("role") == "user"), None)
        # Return at least 2 semantic facts to avoid provider's secondary fallback prompt path,
        # which would overwrite `last_user` and make prompt assertions flaky.
        return json.dumps({"episodic": [], "semantic": ["ok1", "ok2"], "equivalence": []})


def test_attach_frames_configured_over_env():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)
    frames = [
        f"data:image/jpeg;base64,{base64.b64encode(b'x' * 64).decode('ascii')}",
        f"data:image/jpeg;base64,{base64.b64encode(b'y' * 64).decode('ascii')}",
        f"data:image/jpeg;base64,{base64.b64encode(b'z' * 64).decode('ascii')}",
        f"data:image/jpeg;base64,{base64.b64encode(b'w' * 64).decode('ascii')}",
        f"data:image/jpeg;base64,{base64.b64encode(b'v' * 64).decode('ascii')}",
    ]
    ctx = {"slice": {"frames": frames}, "routing_ctx": {"llm_semantic": {"attach_frames": 3}}}
    _ = p.generate_structured(ctx)
    assert adapter.last_user is not None
    assert count_user_images([adapter.last_user]) == 3


def test_include_samples_and_tag_summaries_toggles():
    adapter = CatchAdapter()
    p = M3StyleLLMProvider(adapter=adapter)

    # disable both samples and tag summaries and allowed tags
    ctx = {
        "slice": {"frames": []},
        "routing_ctx": {
            "llm_semantic": {
                "attach_frames": 0,
                "include_samples": False,
                "include_tag_summaries": False,
                "include_allowed_tags": False,
            }
        },
    }
    _ = p.generate_structured(ctx)
    content = flatten_user_text([adapter.last_user] if adapter.last_user else [])
    assert "episodic_samples=" not in content and "semantic_samples=" not in content
    assert "tag_summaries=" not in content
    assert "allowed_tags=" not in content
