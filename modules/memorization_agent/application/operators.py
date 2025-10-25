from __future__ import annotations

"""
Operator registry for pluginizing heavy ops (vision/audio/...).

Usage:
- register_operator(name, func): register a callable with signature func(ctx: dict) -> dict
- get_operator(name): retrieve a registered operator or None
- clear_operators(): clear registry (useful in tests)

Pipeline integration:
- pipeline_steps.step_vision / step_audio will consult registry first; if found, use it; otherwise fallback to built-in logic.
"""

from typing import Any, Callable, Dict, Optional

_REGISTRY: Dict[str, Callable[[Dict[str, Any]], Dict[str, Any]]] = {}


def register_operator(name: str, func: Callable[[Dict[str, Any]], Dict[str, Any]]) -> None:
    _REGISTRY[str(name)] = func


def get_operator(name: str) -> Optional[Callable[[Dict[str, Any]], Dict[str, Any]]]:
    return _REGISTRY.get(str(name))


def clear_operators() -> None:
    _REGISTRY.clear()

