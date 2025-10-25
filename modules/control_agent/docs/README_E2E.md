LLM Provider E2E Tests
======================

This guide explains how to run optional end-to-end tests for real LLM providers using the existing `LLMPort` integration.

Providers supported via LiteLLM adapter:
- GLM (ZhipuAI)
- OpenAI
- OpenRouter
- Gemini

Environment variables
- GLM: `E2E_GLM=1`, `GLM_API_KEY`, optional `GLM_MODEL` (default: `glm-4`)
- OpenAI: `E2E_OPENAI=1`, `OPENAI_API_KEY`, optional `OPENAI_TEST_MODEL` (default: `gpt-4o-mini`)
- OpenRouter: `E2E_OPENROUTER=1`, `OPENROUTER_API_KEY`, optional `OPENROUTER_MODEL` (default: `openrouter/auto`)
- Gemini: `E2E_GEMINI=1`, `GEMINI_API_KEY`, optional `GEMINI_MODEL` (default: `gemini-1.5-flash`)

Run tests
```
# GLM simple + complex planning
export E2E_GLM=1 GLM_API_KEY=... [GLM_MODEL=glm-4]
pytest -q modules/control_agent/tests/integration/test_llm_providers_e2e.py::test_glm_e2e_simple_direct_answer -q
pytest -q modules/control_agent/tests/integration/test_llm_providers_e2e.py::test_glm_e2e_complex_planning -q

# OpenAI simple
export E2E_OPENAI=1 OPENAI_API_KEY=... [OPENAI_TEST_MODEL=gpt-4o-mini]
pytest -q modules/control_agent/tests/integration/test_llm_providers_e2e.py::test_openai_e2e_simple_direct_answer -q

# OpenRouter simple
export E2E_OPENROUTER=1 OPENROUTER_API_KEY=...
pytest -q modules/control_agent/tests/integration/test_llm_providers_e2e.py::test_openrouter_e2e_simple_direct_answer -q

# Gemini simple
export E2E_GEMINI=1 GEMINI_API_KEY=...
pytest -q modules/control_agent/tests/integration/test_llm_providers_e2e.py::test_gemini_e2e_simple_direct_answer -q
```

Notes
- Tests are skipped by default unless the required environment variables are set.
- External network access and provider SDK configuration are required.
- The `state_machine.run()` path will assemble PromptPack+ContextBuilder and capture `usage.total_tokens` when available.

Troubleshooting
- If you see `litellm package not available`, install it: `pip install litellm`
- For OpenAI errors, ensure `OPENAI_API_KEY` is set and the model exists in your account.
- For OpenRouter, ensure `OPENROUTER_API_KEY` is set and the model is allowed.
- For GLM or Gemini, set the correct API key and model.

