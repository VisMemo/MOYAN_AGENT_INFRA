"""Memorization Agent public API.

Vertical slicing inside the module:
- application: Orchestration (watcher, pipeline, mapping)
- domain: Pure models/rules (no IO)
- adapters: Bridges to external services (e.g., Memory SDK)
- ops: Reused operators from m3-agent (video/audio/face/etc.)
- config: Module-specific configuration

Only import from this entry outside this module.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig

__all__ = [
    "Orchestrator",
    "OrchestratorConfig",
    "step_probe",
    "step_slice",
    "step_vision",
    "step_audio",
    "step_fusion",
    "step_build_graph",
    "step_semantic_enhance",
    "step_write_memory",
    "step_report",
]


def __getattr__(name: str) -> Any:
    # Keep import-time side effects out of package import.
    if name in ("Orchestrator", "OrchestratorConfig"):
        from modules.memorization_agent.application import orchestrator as _orch

        return getattr(_orch, name)
    if name.startswith("step_"):
        from modules.memorization_agent.application import pipeline_steps as _steps

        return getattr(_steps, name)
    raise AttributeError(name)


def __dir__() -> list[str]:
    return sorted(set(globals().keys()) | set(__all__))
