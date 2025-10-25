from __future__ import annotations

"""LLMPort protocol (stable contract)."""

from typing import Any, Dict, List, Protocol


class LLMPort(Protocol):
    async def chat(
        self,
        messages: List[Dict[str, Any]],
        tools: List[Dict[str, Any]] | None = None,
        response_format: Dict[str, Any] | None = None,
    ) -> Dict[str, Any]:
        ...
