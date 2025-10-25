from __future__ import annotations

from typing import Any, Dict, List, Optional
import json
import os
import re

from control_agent.ports.llm_port import LLMPort


class LiteLLMAdapter(LLMPort):
    """LiteLLM unified adapter for multiple LLM providers"""

    def __init__(
        self, 
        model: str = "glm-4.6", 
        api_key: Optional[str] = None, 
        base_url: Optional[str] = None,
        max_input_chars: int = 800,
        json_retry_attempts: int = 3,
        **kwargs
    ) -> None:
        self.model = model
        self.api_key = api_key
        self.base_url = base_url
        self.max_input_chars = max_input_chars
        self.json_retry_attempts = json_retry_attempts
        self.extra_kwargs = kwargs
        self._session: Any = None  # For aiohttp session management

    async def __aenter__(self):
        """Async context manager entry"""
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - cleanup resources"""
        await self.close()

    async def close(self):
        """Idempotent cleanup of resources"""
        if self._session and not self._session.closed:
            await self._session.close()
            self._session = None
        
        # Clean up litellm's internal aiohttp sessions
        try:
            import litellm
            if hasattr(litellm, 'aclient_session') and litellm.aclient_session is not None:
                if not litellm.aclient_session.closed:
                    await litellm.aclient_session.close()
                litellm.aclient_session = None
            
            if hasattr(litellm, 'client_session') and litellm.client_session is not None:
                if hasattr(litellm.client_session, 'close'):
                    if hasattr(litellm.client_session, 'closed') and not litellm.client_session.closed:
                        await litellm.client_session.close()
                    elif not hasattr(litellm.client_session, 'closed'):
                        # Sync session, close without await
                        litellm.client_session.close()
                litellm.client_session = None
        except Exception as e:
            # Don't fail cleanup even if litellm cleanup fails
            print(f"[LiteLLM] Cleanup warning: {e}")

    def _check_and_compress_input(self, messages: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Check input length and compress if necessary.
        
        Strategy:
        - Count total characters in user messages
        - If exceeds threshold, replace long messages with summary
        - Preserve system messages and tool definitions intact
        
        Returns:
            Processed messages (original or compressed)
        """
        if not messages:
            return messages
        
        # Calculate total user content length
        total_chars = sum(
            len(str(msg.get("content", ""))) 
            for msg in messages 
            if msg.get("role") == "user"
        )
        
        # Short input - no processing needed
        if total_chars <= self.max_input_chars:
            return messages
        
        # Compress: replace long user messages with summary
        compressed = []
        for msg in messages:
            if msg.get("role") == "user" and len(str(msg.get("content", ""))) > self.max_input_chars:
                # Summarize long input
                original_content = str(msg.get("content", ""))
                summary = self._summarize_long_input(original_content)
                compressed.append({
                    **msg,
                    "content": f"[输入已自动摘要，原长度{len(original_content)}字符]\n{summary}"
                })
            else:
                compressed.append(msg)
        
        return compressed

    def _summarize_long_input(self, text: str) -> str:
        """
        Simple rule-based summarization for long inputs.
        
        Strategy:
        - Extract first 200 chars (context)
        - Extract last 100 chars (recent intent)
        - Add length indicator
        
        For production: replace with LLM-based summarization
        """
        if len(text) <= 500:
            return text
        
        first_part = text[:200].strip()
        last_part = text[-100:].strip()
        
        return f"{first_part}\n\n[...中间省略{len(text) - 300}字符...]\n\n{last_part}"

    def _extract_json_from_response(self, content: str) -> Optional[Dict[str, Any]]:
        """
        Robust JSON extraction with self-repair.
        
        Strategies:
        1. Direct parse
        2. Extract from code blocks (```json ... ```)
        3. Find first { ... } or [ ... ] pair
        4. Repair common format errors (trailing commas, quotes)
        
        Returns:
            Parsed JSON object or None
        """
        if not content or not content.strip():
            return None
        
        # Strategy 1: Direct parse
        try:
            return json.loads(content)
        except json.JSONDecodeError:
            pass
        
        # Strategy 2: Extract from code blocks
        code_block_pattern = r"```(?:json)?\s*\n(.*?)\n```"
        matches = re.findall(code_block_pattern, content, re.DOTALL)
        if matches:
            for match in matches:
                try:
                    return json.loads(match.strip())
                except json.JSONDecodeError:
                    pass
        
        # Strategy 3: Find first balanced JSON object/array via stack scan
        def _find_first_balanced_json(text: str) -> Optional[str]:
            opens = {"{": "}", "[": "]"}
            n = len(text)
            i = 0
            while i < n:
                ch = text[i]
                if ch in opens:
                    stack = [opens[ch]]
                    j = i + 1
                    while j < n and stack:
                        cj = text[j]
                        if cj in opens:
                            stack.append(opens[cj])
                        elif stack and cj == stack[-1]:
                            stack.pop()
                        j += 1
                    if not stack:
                        # candidate slice [i:j)
                        candidate = text[i:j]
                        return candidate
                i += 1
            return None

        candidate = _find_first_balanced_json(content)
        if candidate:
            try:
                return json.loads(candidate)
            except json.JSONDecodeError:
                pass
        
        # Strategy 4: Repair common errors (simple attempt)
        # Remove trailing commas before } or ]
        repaired = re.sub(r',\s*([}\]])', r'\1', content)
        try:
            return json.loads(repaired)
        except json.JSONDecodeError:
            pass
        
        return None

    async def chat(
        self, 
        messages: List[Dict[str, Any]], 
        tools: List[Dict[str, Any]] | None = None,
        response_format: Dict[str, Any] | None = None
    ) -> Dict[str, Any]:
        """
        Unified chat completion using lite_llm
        
        Args:
            messages: Chat messages
            tools: Optional tool definitions for function calling
            response_format: Optional JSON schema for structured output
                            Format: {"type": "json_schema", "json_schema": {...}}
        
        Returns:
            Dict with 'content' and 'usage' keys
        """
        try:
            import litellm
        except Exception as e:
            raise RuntimeError("litellm package not available. Install with: pip install litellm") from e

        # Set environment variables if provided
        if self.api_key:
            # Set GLM credentials specifically
            if "glm" in self.model.lower():
                os.environ["ZHIPUAI_API_KEY"] = self.api_key
            elif self.model.startswith("gpt"):
                os.environ["OPENAI_API_KEY"] = self.api_key
            elif self.model.startswith("claude"):
                os.environ["ANTHROPIC_API_KEY"] = self.api_key
            elif self.model.startswith("gemini"):
                os.environ["GEMINI_API_KEY"] = self.api_key
            elif "/" in self.model:  # OpenRouter format
                os.environ["OPENROUTER_API_KEY"] = self.api_key

        if self.base_url:
            os.environ["OPENAI_API_BASE"] = self.base_url

        # Prepare and compress messages
        prepared_messages: List[Dict[str, Any]] = []
        if messages:
            for message in messages:
                if isinstance(message, dict):
                    prepared_messages.append({**message})
                else:
                    prepared_messages.append(message)

        if not prepared_messages:
            prepared_messages = [
                {
                    "role": "user",
                    "content": "请按照既定的 JSON schema 返回结果，禁止输出除 JSON 之外的文本。",
                }
            ]
        
        # Apply input compression if needed
        prepared_messages = self._check_and_compress_input(prepared_messages)

        # Prepare completion parameters
        completion_kwargs = {
            "model": self.model,
            "messages": prepared_messages,
            "temperature": 0.2,
            "max_tokens": 1000,
            **self.extra_kwargs
        }

        if tools:
            completion_kwargs["tools"] = tools
        
        # Add response_format for structured output (JSON Schema)
        if response_format:
            completion_kwargs["response_format"] = response_format

        # Retry loop for JSON extraction
        last_exception = None
        for attempt in range(self.json_retry_attempts):
            try:
                response = await litellm.acompletion(**completion_kwargs)

                choice = response.choices[0] if response.choices else None
                message = getattr(choice, "message", None) if choice else None

                # LiteLLM may return parsed JSON when response_format is provided
                parsed_payload: Any = None
                if message is not None:
                    parsed_payload = getattr(message, "parsed", None)
                    if parsed_payload is None and isinstance(message, dict):
                        parsed_payload = message.get("parsed")

                if isinstance(parsed_payload, str):
                    try:
                        parsed_payload = json.loads(parsed_payload)
                    except Exception:
                        pass

                content: Any = ""
                if message is not None:
                    content = getattr(message, "content", "")
                if not content and isinstance(choice, dict):
                    content = choice.get("message", {}).get("content", "")

                # Enhanced JSON extraction for response_format scenarios
                if response_format and not parsed_payload and content:
                    # Try robust extraction
                    extracted = self._extract_json_from_response(content)
                    if extracted:
                        parsed_payload = extracted
                    elif attempt < self.json_retry_attempts - 1:
                        # Retry if extraction failed and we have attempts left
                        print(f"[LiteLLM] JSON extraction failed (attempt {attempt + 1}/{self.json_retry_attempts}), retrying...")
                        continue

                usage = {
                    "total_tokens": response.usage.total_tokens if response.usage else 0,
                    "prompt_tokens": response.usage.prompt_tokens if response.usage else 0,
                    "completion_tokens": response.usage.completion_tokens if response.usage else 0
                }

                result: Dict[str, Any] = {"content": content, "usage": usage}
                if parsed_payload is not None:
                    result["parsed"] = parsed_payload
                result["raw_response"] = response

                return result

            except Exception as e:
                last_exception = e
                if attempt < self.json_retry_attempts - 1:
                    print(f"[LiteLLM] Request failed (attempt {attempt + 1}/{self.json_retry_attempts}): {e}, retrying...")
                    continue
                else:
                    print(f"[LiteLLM] All retry attempts exhausted. Last error: {e}")
                    raise


def build_glm_adapter() -> LiteLLMAdapter:
    """Build GLM adapter using provided credentials"""
    api_key = os.getenv("ZHIPUAI_API_KEY")
    if not api_key:
        raise RuntimeError("ZHIPUAI_API_KEY not set. Please export your API key for GLM usage.")
    base_url = os.getenv("ZHIPUAI_API_BASE")
    return LiteLLMAdapter(
        model="glm-4.6",
        api_key=api_key,
        base_url=base_url,
    )


def build_openrouter_adapter(model: str = "moonshotai/kimi-k2:free") -> LiteLLMAdapter:
    """Build OpenRouter adapter using provided credentials"""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        raise RuntimeError("OPENROUTER_API_KEY not set. Please export your API key for OpenRouter usage.")
    return LiteLLMAdapter(
        model=f"openrouter/{model}",
        api_key=api_key,
    )


def build_from_config(cfg: Dict[str, Any], route: str = "simple") -> LiteLLMAdapter:
    """Build LLM adapter from configuration"""
    model = cfg.get("llm_profiles", {}).get(route, {}).get("model") or cfg.get("llm_profiles", {}).get("simple", {}).get("model") or "glm-4.6"
    
    # Check if OpenRouter is configured
    if os.getenv("E2E_OPENROUTER"):
        openrouter_model = os.getenv("OPENROUTER_MODEL", "moonshotai/kimi-k2:free")
        return build_openrouter_adapter(openrouter_model)
    
    return LiteLLMAdapter(model=model)
