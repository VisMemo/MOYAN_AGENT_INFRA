from __future__ import annotations

"""ControlService orchestrates the end-to-end control flow (skeleton).

No business logic is implemented in Phase 1. Only contracts are defined.
"""

from dataclasses import dataclass
from typing import Optional, Dict, Any, List

from ..domain.models import ControlResult
from ..ports.device_port import DevicePort
from ..ports.memory_port import MemoryPort
from .context.builder import ContextBuilder
from .router import Router
from . import state_machine


@dataclass
class ControlService:
    memory: MemoryPort
    device: DevicePort
    context_builder: Optional[ContextBuilder] = None
    router: Optional[Router] = None
    risk_policy: Optional[Dict[str, Any]] = None

    async def handle(self, *, intent_text: str, user_id: List[str], memory_domain: Optional[str] = None, run_id: Optional[str] = None) -> ControlResult:
        """Main entry for handling a control request (Happy Path minimal)."""
        builder = self.context_builder or ContextBuilder()
        router = self.router or Router(llm=None)

        session = {
            "user_id": user_id,
            "memory_domain": memory_domain,
            "run_id": run_id,
            "intent_text": intent_text,
        }
        ctx = {
            "memory_port": self.memory,
            "device_port": self.device,
            "context_builder": builder,
            "router": router,
            "risk_policy": self.risk_policy or {"security_devices_pattern": "lock|door|alarm"},
        }

        return await state_machine.run(session, ctx)
