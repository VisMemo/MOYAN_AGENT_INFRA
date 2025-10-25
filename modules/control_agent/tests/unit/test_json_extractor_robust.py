from __future__ import annotations

from control_agent.adapters.llm.lite_llm_adapter import LiteLLMAdapter


def test_json_extractor_from_code_block() -> None:
    adapter = LiteLLMAdapter()
    content = """
    noise before
    ```json
    {"a": 1, "b": 2}
    ```
    noise after
    """
    parsed = adapter._extract_json_from_response(content)
    assert isinstance(parsed, dict)
    assert parsed["a"] == 1 and parsed["b"] == 2


def test_json_extractor_balanced_scan() -> None:
    adapter = LiteLLMAdapter()
    content = "prefix text {\n  \"b\": [1, {\n    \"c\": 2\n  }]\n} suffix text"
    parsed = adapter._extract_json_from_response(content)
    assert isinstance(parsed, dict)
    assert parsed["b"][1]["c"] == 2

