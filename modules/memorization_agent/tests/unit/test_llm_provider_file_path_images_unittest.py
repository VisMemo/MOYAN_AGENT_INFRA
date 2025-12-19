import json
import tempfile
import unittest

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider


class _DummyAdapter:
    def __init__(self, *, kind: str) -> None:
        self.kind = kind
        self.last_messages = None
        self.last_response_format = None

    def generate(self, messages, response_format=None) -> str:
        self.last_messages = messages
        self.last_response_format = response_format
        return json.dumps({"semantic_timeline": [{"text": "ok"}], "equivalence": []})


class TestLLMProviderFilePathImages(unittest.TestCase):
    def test_openrouter_converts_file_path_to_data_url(self):
        adapter = _DummyAdapter(kind="openrouter_http")
        provider = M3StyleLLMProvider(adapter=adapter)
        with tempfile.NamedTemporaryFile(suffix=".jpg") as fh:
            fh.write(b"not-a-real-jpeg")
            fh.flush()
            ctx = {
                "slice": {"frames": [fh.name]},
                "routing_ctx": {"llm_semantic": {"attach_frames": 1, "batch": {"mode": "single"}}},
                "evidences": [],
                "asr_memories": [],
                "vg": None,
            }
            provider.generate_structured(ctx)

        self.assertIsNotNone(adapter.last_messages)
        self.assertTrue(isinstance(adapter.last_messages, list) and adapter.last_messages)
        msg0 = adapter.last_messages[0]
        parts = msg0.get("content") or []
        img_parts = [p for p in parts if isinstance(p, dict) and p.get("type") == "image_url"]
        self.assertTrue(img_parts, "expected at least one image_url part")
        url = img_parts[0].get("image_url", {}).get("url")
        self.assertTrue(isinstance(url, str) and url.startswith("data:image/"), f"unexpected image_url: {url}")


if __name__ == "__main__":
    unittest.main()

