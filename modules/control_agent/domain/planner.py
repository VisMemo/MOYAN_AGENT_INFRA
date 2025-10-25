from __future__ import annotations

"""Planner (configuration-driven, pure function)."""

from typing import Any, Dict, List

from control_agent.domain.models import ExecutionPlan, Action
from control_agent.prompts import get_registry


async def generate_plan(
    intent: str,
    memory_slice: Dict[str, Any],
    device_states: Dict[str, Any],
    preferences: Dict[str, Any],
    domain: str = "home"
) -> ExecutionPlan:
    """Generate execution plan based on intent and domain configuration.

    Args:
        intent: Intent string (e.g., "turn_on_light", "measure_blood_pressure")
        memory_slice: Memory context containing slots
        device_states: Current device states
        preferences: User preferences
        domain: Domain identifier (default: "home")

    Returns:
        ExecutionPlan with actions derived from domain entities
    """
    slots = memory_slice.get("slots", {}) if isinstance(memory_slice, dict) else {}
    registry = get_registry()

    # Parse intent: format is usually "{action}_{device}" (e.g., "turn_on_light")
    # Use rsplit to split from right, so "turn_on_light" → ["turn_on", "light"]
    intent_parts = intent.rsplit("_", 1)
    action_name = intent_parts[0] if len(intent_parts) > 0 else "unknown"
    device_id = intent_parts[1] if len(intent_parts) > 1 else slots.get("device", "unknown")

    actions: List[Action] = []

    # Get device configuration
    devices = registry.get_entities(domain, "devices")
    device_config = next((d for d in devices if d.get("id") == device_id), None)

    if device_config:
        # Determine target based on room/space slot
        room_or_space = slots.get("room") or slots.get("space", "default")
        target = f"{device_id}.{room_or_space}"

        # Get default timeout from device config (fallback to 3000ms)
        timeout_ms = device_config.get("timeout_ms", 3000)
        risk_level = device_config.get("risk_level", "low")

        # Build action description
        device_name = device_config.get("name", device_id)
        description = f"{action_name.replace('_', ' ').title()} {device_name}"

        actions.append(
            Action(
                action_id="a1",
                name=action_name,
                target=target,
                description=description,
                category="device",
                timeout_ms=timeout_ms if risk_level == "high" else 3000,
            )
        )
    else:
        # Unknown intent/device → noop
        actions.append(
            Action(
                action_id="a0",
                name="noop",
                target="none",
                description="No operation (unknown intent/device)",
                category="noop"
            )
        )

    return ExecutionPlan(
        plan_id="plan-0",
        actions=actions,
        metadata={"slots": slots, "intent": intent, "domain": domain}
    )
