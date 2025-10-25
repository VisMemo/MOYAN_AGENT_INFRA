"""Control Agent public API (stable exports)

This module exposes a minimal, stable surface for other modules to depend on.
Implementation resides in the subpackages following the hexagonal architecture
defined in docs/2-Abstract_Layers_and_Project_Structure.md.
"""

from importlib import import_module

__all__ = [
    "ControlService",
    "ExecutionPlan",
    "Action",
    "ControlResult",
    "ConfirmationRequest",
    "ConfirmationResponse",
    "RiskAssessment",
    "MemoryPort",
    "DevicePort",
    "DeviceResult",
]


def __getattr__(name: str):  # pragma: no cover - thin proxy
    if name == "ControlService":
        return import_module(".application.control_service", __name__).ControlService
    if name in {"ExecutionPlan", "Action", "ControlResult", "ConfirmationRequest", "ConfirmationResponse", "RiskAssessment"}:
        mod = import_module(".domain.models", __name__)
        return getattr(mod, name)
    if name in {"MemoryPort"}:
        return import_module(".ports.memory_port", __name__).MemoryPort
    if name in {"DevicePort", "DeviceResult"}:
        mod = import_module(".ports.device_port", __name__)
        return getattr(mod, name)
    raise AttributeError(name)
