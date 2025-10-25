from __future__ import annotations

"""LLM Adapter using LiteLLM to unify providers with minimal Python-side code.

Usage:
- Provide a callable: LLMAdapter(callable).generate(messages, response_format)
- Or build from env via build_llm_from_env() (returns None if not configured)

Supported via LiteLLM by model string + env keys (examples):
- OpenAI:            model="gpt-4o-mini"             + OPENAI_API_KEY
- OpenRouter:        model="openrouter/<model>"      + OPENROUTER_API_KEY (base handled by LiteLLM)
- DeepSeek:          model="deepseek-chat"           + DEEPSEEK_API_KEY
- Moonshot (Kimi):   model="moonshot-v1-8k"          + MOONSHOT_API_KEY
- Qwen (DashScope):  model="qwen2.5"                 + DASHSCOPE_API_KEY
- GLM (ZhipuAI):     model="glm-4"                   + ZHIPUAI_API_KEY
- Gemini:            model="gemini/gemini-1.5-flash" + GOOGLE_API_KEY
- OpenAI-compatible custom endpoint: set LLM_BASE_URL + LLM_API_KEY + LLM_MODEL

If not configured, returns None and callers should fallback to heuristics.
"""

from typing import Any, Callable, Dict, List, Optional
import os
import json

# Be robust about env loading: load both repo root .env and module-specific .env
try:
    from dotenv import load_dotenv  # type: ignore
    # load root .env (CWD)
    load_dotenv()
    # load memory module config .env with override to ensure keys present
    _MEM_ENV = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "config", ".env"))
    if os.path.exists(_MEM_ENV):
        load_dotenv(_MEM_ENV, override=True)
except Exception:
    pass


class LLMAdapter:
    def __init__(self, fn: Callable[[List[Dict[str, Any]], Optional[Dict[str, Any]]], str]) -> None:
        self._fn = fn

    def generate(self, messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        return self._fn(messages, response_format)


def _map_messages_for_multimodal(messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Map our generic messages (may contain 'media') into a format that LiteLLM/OpenAI-compatible endpoints understand.

    Our convention:
    - Each message may have a 'media': [{"type": "image", "data_url": "data:image/jpeg;base64,..."}, ...]
    - We transform such a message into OpenAI vision-style content parts:
        {"role": "user", "content": [
            {"type": "text", "text": "...original content string..."},
            {"type": "image_url", "image_url": {"url": "data:image/..."}},
            ...
        ]}
    - If content is not a string, we keep it as-is and append image_url parts if possible.

    This generic mapping tends to work with many providers via LiteLLM. Providers that don't
    support images should ignore the non-text parts or return an error upstream.
    """
    out: List[Dict[str, Any]] = []
    for m in messages:
        media = m.get("media")
        if not media:
            out.append(m)
            continue
        parts: List[Dict[str, Any]] = []
        content = m.get("content")
        if isinstance(content, str):
            parts.append({"type": "text", "text": content})
        elif isinstance(content, list):
            # assume already in parts form; keep
            parts.extend(content)
        elif content is not None:
            parts.append({"type": "text", "text": str(content)})
        # add images
        for x in media:
            if isinstance(x, dict) and x.get("type") == "image" and x.get("data_url"):
                parts.append({"type": "image_url", "image_url": {"url": str(x.get("data_url"))}})
        nm = {k: v for k, v in m.items() if k != "content" and k != "media"}
        nm["content"] = parts
        out.append(nm)
    return out


def _litellm_adapter(
    model: str,
    api_base: Optional[str] = None,
    api_key: Optional[str] = None,
) -> Optional[LLMAdapter]:
    """Build an adapter using LiteLLM to unify providers.

    If api_base/api_key is provided, route via custom OpenAI-compatible endpoint.
    Otherwise, LiteLLM will infer provider from model string + env keys.
    """
    try:
        import litellm  # type: ignore

        def _fn(messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
            params: Dict[str, Any] = {"model": model, "messages": messages}
            # Respect YAML-configured mapping strategy
            try:
                from modules.memory.application.config import load_memory_config, get_llm_multimodal_mapping  # type: ignore
                cfg = load_memory_config()
                strategy = get_llm_multimodal_mapping(cfg)
            except Exception:
                strategy = "generic_image_url"
            if strategy == "generic_image_url":
                try:
                    params["messages"] = _map_messages_for_multimodal(messages)
                except Exception:
                    pass
            if api_base:
                params["api_base"] = api_base
            if api_key:
                params["api_key"] = api_key
            if response_format is not None:
                params["response_format"] = response_format
            resp = litellm.completion(**params)
            try:
                # chat style response
                content = resp.choices[0].message["content"]  # type: ignore
            except Exception:
                # text style response
                content = getattr(resp, "choices", [{}])[0].get("text", "{}")  # type: ignore
            return content or "{}"

        return LLMAdapter(_fn)
    except Exception:
        return None


def _glm_http_adapter(model: str, api_key: str, api_base: Optional[str] = None) -> Optional[LLMAdapter]:
    """Direct HTTP adapter for GLM chat completions (avoids provider autodetection issues).

    - Accepts OpenAI-style messages with content parts (text / image_url)
    - POSTs to https://open.bigmodel.cn/api/coding/paas/v4/chat/completions by default
    - Ignores response_format (service may not support OpenAI response_format)
    """
    try:
        import requests  # type: ignore
    except Exception:
        return None

    base = (api_base or "https://open.bigmodel.cn/api/coding/paas/v4").rstrip("/")
    url = f"{base}/chat/completions"

    # normalize model – GLM 接口对大小写宽松，但与直连探针一致更稳妥
    mdl = model
    try:
        if model.strip().lower() == "glm-4.5v":
            mdl = "GLM-4.5V"
    except Exception:
        pass

    def _fn(messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
        # Map chat_api style `media` → OpenAI content parts to ensure images are delivered
        try:
            mapped_msgs = _map_messages_for_multimodal(messages)
        except Exception:
            mapped_msgs = messages

        payload: Dict[str, Any] = {
            "model": mdl,
            "messages": mapped_msgs,
            "stream": False,
            "max_tokens": 512,
            "temperature": 0.0,
        }
        # GLM 官方未宣称支持 OpenAI response_format；若被要求严格 JSON，请在调用者侧做提示词约束与解析兜底
        try:
            r = requests.post(url, headers=headers, json=payload, timeout=60)
            r.raise_for_status()
            data = r.json()
            # 兼容多种承载位置：message.content / message.reasoning_content / choices[].content / 顶层 output_text
            content = ""
            try:
                msg = (data.get("choices") or [{}])[0].get("message", {})
                content = msg.get("content") or msg.get("reasoning_content") or ""
            except Exception:
                content = ""
            if not content:
                try:
                    content = (data.get("choices") or [{}])[0].get("content") or ""
                except Exception:
                    pass
            if not content:
                content = (
                    data.get("output_text")
                    or (data.get("output") or {}).get("text")
                    or ""
                )
            # fallbacks: 部分返回将 JSON 包在文本中（如 <|begin_of_box|>...）—调用者可自行剥壳
            return content or json.dumps(data, ensure_ascii=False)
        except Exception as e:
            raise RuntimeError(f"glm_http_error: {e}")

    return LLMAdapter(_fn)


def build_llm_from_env() -> Optional[LLMAdapter]:
    """Construct an LLMAdapter from environment variables.

    Priority:
    - If custom OpenAI-compatible base is set (LLM_BASE_URL + LLM_API_KEY + LLM_MODEL) -> use that
    - Else if LLM_MODEL is set -> let LiteLLM route by model name + env keys
    - Else return None
    """
    # Custom OpenAI-compatible base
    base = os.getenv("LLM_BASE_URL")
    key = os.getenv("LLM_API_KEY")
    model = os.getenv("LLM_MODEL")
    if base and key and model:
        return _litellm_adapter(model=model, api_base=base, api_key=key)

    # Direct model routing via LiteLLM
    model2 = os.getenv("LLM_MODEL")
    if model2:
        return _litellm_adapter(model=model2)

    # Specific providers via env keys (heuristic)
    # OpenRouter: follow LiteLLM's model naming convention `openrouter/<provider_or_model>`
    if os.getenv("OPENROUTER_API_KEY"):
        m = os.getenv("OPENROUTER_MODEL", "gpt-4o-mini")
        # auto-prefix if not already namespaced
        if not str(m).startswith("openrouter/"):
            m = f"openrouter/{m}"
        return _litellm_adapter(model=m, api_key=os.getenv("OPENROUTER_API_KEY"))
    # OpenAI
    if os.getenv("OPENAI_API_KEY"):
        m = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        return _litellm_adapter(model=m)
    # DeepSeek
    if os.getenv("DEEPSEEK_API_KEY"):
        m = os.getenv("DEEPSEEK_MODEL", "deepseek-chat")
        return _litellm_adapter(model=m, api_base="https://api.deepseek.com", api_key=os.getenv("DEEPSEEK_API_KEY"))
    # Moonshot
    if os.getenv("MOONSHOT_API_KEY"):
        m = os.getenv("MOONSHOT_MODEL", "moonshot-v1-8k")
        return _litellm_adapter(model=m, api_base="https://api.moonshot.cn/v1", api_key=os.getenv("MOONSHOT_API_KEY"))
    # Qwen
    if os.getenv("DASHSCOPE_API_KEY") or os.getenv("QWEN_API_KEY"):
        m = os.getenv("QWEN_MODEL", "qwen2.5")
        api_key = os.getenv("DASHSCOPE_API_KEY") or os.getenv("QWEN_API_KEY")
        return _litellm_adapter(model=m, api_base="https://dashscope.aliyuncs.com/compatible-mode/v1", api_key=api_key)
    # GLM
    if os.getenv("ZHIPUAI_API_KEY") or os.getenv("GLM_API_KEY"):
        m = os.getenv("GLM_MODEL", "glm-4.6")
        api_key = os.getenv("ZHIPUAI_API_KEY") or os.getenv("GLM_API_KEY")
        # GLM Coding 接口使用全量路径 https://open.bigmodel.cn/api/coding/paas/v4/chat/completions
        # LiteLLM 会在 api_base 后附加 /chat/completions，因此这里使用到 /paas/v4 级别
        return _litellm_adapter(
            model=m,
            api_base="https://open.bigmodel.cn/api/coding/paas/v4",
            api_key=api_key,
        )
    # Gemini
    if os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"):
        m = os.getenv("GEMINI_MODEL", "gemini/gemini-1.5-flash")
        return _litellm_adapter(model=m)

    return None


def build_llm_from_config(kind: str = "text") -> Optional[LLMAdapter]:
    """Construct an LLMAdapter from memory.config.yaml selections for the given kind.

    - kind: 'text' or 'multimodal'
    - Uses env-provided API keys; picks model/provider from YAML
    - Applies multimodal mapping_strategy (generic_image_url/none) when kind='multimodal'
    """
    try:
        from modules.memory.application.config import load_memory_config, get_llm_selection, get_llm_multimodal_mapping  # type: ignore
    except Exception:
        return None
    cfg = load_memory_config()
    sel = get_llm_selection(cfg, kind)
    provider = (sel.get("provider") or "").lower()
    model = sel.get("model") or ""
    if not model:
        return build_llm_from_env()

    # Map provider to LiteLLM model string
    m_final = model
    if provider == "openrouter":
        if not model.startswith("openrouter/"):
            m_final = f"openrouter/{model}"
    # For openai/ gemini/ qwen/ glm, LiteLLM recognizes by model string and env; keep as-is
    # For openai_compat/custom, prefer env LLM_BASE_URL/LLM_API_KEY; if set, handled by build_llm_from_env fallback

    # Build adapter via LiteLLM
    try:
        import litellm  # type: ignore
    except Exception:
        return None

    # reuse _litellm_adapter and apply mapping based on strategy
    base = None
    key = None
    if provider == "openai_compat" and os.getenv("LLM_BASE_URL") and os.getenv("LLM_API_KEY"):
        base = os.getenv("LLM_BASE_URL")
        key = os.getenv("LLM_API_KEY")
    elif provider == "glm":
        # Prefer direct HTTP adapter for GLM to avoid provider autodetection issues in litellm
        key = os.getenv("ZHIPUAI_API_KEY") or os.getenv("GLM_API_KEY")
        if key:
            ad = _glm_http_adapter(model=m_final, api_key=key, api_base=os.getenv("GLM_API_BASE"))
            if ad is not None:
                # Wrap later for multimodal mapping
                return ad
        # Fallback: try litellm with explicit namespacing if key missing or requests not available
        if not m_final.lower().startswith("zhipuai/"):
            m_final = f"zhipuai/{m_final}"
        base = None

    adapter = _litellm_adapter(model=m_final, api_base=base, api_key=key)
    if adapter is None:
        return build_llm_from_env()

    # Wrap to enforce mapping strategy for multimodal
    if kind == "multimodal":
        strategy = get_llm_multimodal_mapping(cfg)
        if strategy == "generic_image_url":
            inner = adapter

            def _fn(messages: List[Dict[str, Any]], response_format: Optional[Dict[str, Any]] = None) -> str:
                try:
                    msgs = _map_messages_for_multimodal(messages)
                except Exception:
                    msgs = messages
                return inner.generate(msgs, response_format)

            return LLMAdapter(_fn)
    return adapter
