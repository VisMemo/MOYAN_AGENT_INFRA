from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional


@dataclass
class ModePolicy:
    enable_retrieval: bool
    enable_plan: bool
    enable_risk: bool
    require_confirmation: bool
    enable_execute: bool
    enable_concurrency: bool
    tools: List[str]
    tool_choice: str  # 'none' | 'auto'
    tail_history_n: int


@dataclass
class LLMProfile:
    model: str
    temperature: float
    max_output_tokens: int
    response_format: str = "json"
    tool_choice: str = "auto"
    reasoning: bool = False


@dataclass
class PromptPack:
    base_pack: str = "base"
    overlay: Optional[str] = None  # 'simple' | 'tool' | 'complex'


def mode_hint_from_route(route: str) -> str:
    """Return 'task' for complex, otherwise 'short'."""
    return "task" if route == "complex" else "short"


def build_mode_policy_for_route(route: str) -> ModePolicy:
    if route == "simple":
        return ModePolicy(
            enable_retrieval=False,
            enable_plan=False,
            enable_risk=False,
            require_confirmation=False,
            enable_execute=False,
            enable_concurrency=False,
            tools=[],
            tool_choice="none",
            tail_history_n=2,
        )
    if route == "tool":
        return ModePolicy(
            enable_retrieval=True,
            enable_plan=True,
            enable_risk=True,
            require_confirmation=True,
            enable_execute=True,
            enable_concurrency=False,
            tools=["DevicePort", "MemoryPort"],
            tool_choice="auto",
            tail_history_n=4,
        )
    # complex
    return ModePolicy(
        enable_retrieval=True,
        enable_plan=True,
        enable_risk=True,
        require_confirmation=True,
        enable_execute=True,
        enable_concurrency=True,
        tools=["DevicePort", "MemoryPort"],
        tool_choice="auto",
        tail_history_n=8,
    )


def select_llm_profile_for_route(route: str) -> LLMProfile:
    if route == "simple":
        return LLMProfile(model="gpt-4o-mini", temperature=0.2, max_output_tokens=512, response_format="json", tool_choice="none")
    if route == "tool":
        return LLMProfile(model="gpt-4o", temperature=0.2, max_output_tokens=1024, response_format="json", tool_choice="auto")
    return LLMProfile(model="gpt-4.1", temperature=0.1, max_output_tokens=2048, response_format="json", tool_choice="auto", reasoning=True)


def build_prompt_pack_for_route(route: str) -> PromptPack:
    return PromptPack(base_pack="base", overlay=route)

