from __future__ import annotations

"""Configuration loader and selectors (no external YAML dependency).

This module accepts a Python dict (already parsed from YAML/TOML/JSON by caller)
and produces typed policies/profiles with defaults and overrides merged.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, Optional

from control_agent.types.policy import ModePolicy, LLMProfile


@dataclass
class ControlAgentConfig:
    router: Dict[str, Any] = field(default_factory=dict)
    session: Dict[str, Any] = field(default_factory=dict)
    tail: Dict[str, Any] = field(default_factory=dict)
    retrieval: Dict[str, Any] = field(default_factory=dict)
    llm_profiles: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    mode_policy_overrides: Dict[str, Dict[str, Any]] = field(default_factory=dict)
    execution: Dict[str, Any] = field(default_factory=dict)
    observability: Dict[str, Any] = field(default_factory=dict)
    memory: Dict[str, Any] = field(default_factory=dict)
    cal_gateway: Dict[str, Any] = field(default_factory=dict)
    risk_policy: Dict[str, Any] = field(default_factory=dict)
    security: Dict[str, Any] = field(default_factory=dict)


def load_config(data: Optional[Dict[str, Any]]) -> ControlAgentConfig:
    data = data or {}
    return ControlAgentConfig(
        router=data.get("router", {}),
        session=data.get("session", {}),
        tail=data.get("tail", {}),
        retrieval=data.get("retrieval", {}),
        llm_profiles=data.get("llm_profiles", {}),
        mode_policy_overrides=data.get("mode_policy_overrides", {}),
        execution=data.get("execution", {}),
        observability=data.get("observability", {}),
        memory=data.get("memory", {}),
        cal_gateway=data.get("cal_gateway", {}),
        risk_policy=data.get("risk_policy", {}),
        security=data.get("security", {}),
    )


def build_mode_policy_from_config(route: str, cfg: ControlAgentConfig) -> ModePolicy:
    # defaults consistent with docs (02/04)
    base = {
        "simple": dict(
            enable_retrieval=False,
            enable_plan=False,
            enable_risk=False,
            require_confirmation=False,
            enable_execute=False,
            enable_concurrency=False,
            tools=[],
            tool_choice="none",
            tail_history_n=2,
        ),
        "tool": dict(
            enable_retrieval=True,
            enable_plan=True,
            enable_risk=True,
            require_confirmation=True,
            enable_execute=True,
            enable_concurrency=False,
            tools=["DevicePort", "MemoryPort"],
            tool_choice="auto",
            tail_history_n=4,
        ),
        "complex": dict(
            enable_retrieval=True,
            enable_plan=True,
            enable_risk=True,
            require_confirmation=True,
            enable_execute=True,
            enable_concurrency=True,
            tools=["DevicePort", "MemoryPort"],
            tool_choice="auto",
            tail_history_n=8,
        ),
    }
    merged = {**base.get(route, base["tool"]) }
    # allow overrides under mode_policy_overrides.{route}
    overrides = (cfg.mode_policy_overrides or {}).get(route, {})
    for k, v in overrides.items():
        merged[k] = v
    # also allow tail overrides under tail.simple/tool/complex (compat)
    tail_key = f"{route}_tail_history_n"
    if tail_key in (cfg.tail or {}):
        merged["tail_history_n"] = cfg.tail[tail_key]
    return ModePolicy(**merged)


def select_llm_profile_from_config(route: str, cfg: ControlAgentConfig) -> LLMProfile:
    profile = (cfg.llm_profiles or {}).get(route)
    if profile:
        return LLMProfile(
            model=profile.get("model", "gpt-4o-mini" if route == "simple" else "gpt-4o"),
            temperature=float(profile.get("temperature", 0.2 if route != "complex" else 0.1)),
            max_output_tokens=int(profile.get("max_output_tokens", 512 if route == "simple" else (1024 if route == "tool" else 2048))),
            response_format=str(profile.get("response_format", "json")),
            tool_choice=str(profile.get("tool_choice", "none" if route == "simple" else "auto")),
            reasoning=bool(profile.get("reasoning", route == "complex")),
        )
    # fallback defaults
    if route == "simple":
        return LLMProfile(model="gpt-4o-mini", temperature=0.2, max_output_tokens=512, response_format="json", tool_choice="none")
    if route == "tool":
        return LLMProfile(model="gpt-4o", temperature=0.2, max_output_tokens=1024, response_format="json", tool_choice="auto")
    return LLMProfile(model="gpt-4.1", temperature=0.1, max_output_tokens=2048, response_format="json", tool_choice="auto", reasoning=True)
