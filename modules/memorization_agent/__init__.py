"""Memorization Agent public API.

Vertical slicing inside the module:
- application: Orchestration (watcher, pipeline, mapping)
- domain: Pure models/rules (no IO)
- adapters: Bridges to external services (e.g., Memory SDK)
- ops: Reused operators from m3-agent (video/audio/face/etc.)
- config: Module-specific configuration

Only import from this entry outside this module.
"""

from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application import pipeline_steps as _steps

# Expose default pipeline steps (DAG mode)
step_probe = _steps.step_probe
step_slice = _steps.step_slice
step_vision = _steps.step_vision
step_audio = _steps.step_audio
step_fusion = _steps.step_fusion
step_build_graph = _steps.step_build_graph
step_semantic_enhance = _steps.step_semantic_enhance
step_write_memory = _steps.step_write_memory
step_report = _steps.step_report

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
