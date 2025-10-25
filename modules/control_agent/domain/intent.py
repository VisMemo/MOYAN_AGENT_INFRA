from __future__ import annotations

"""Intent extraction (configuration-driven, pure function)."""

from typing import Any, Dict, List

from control_agent.prompts import get_registry


def extract(
    intent_text: str,
    memory_slice: Dict[str, Any],
    history: List[Dict[str, Any]],
    domain: str = "home"
) -> Dict[str, Any]:
    """Extract intent, slots and confidence from user input (configuration-driven).

    Args:
        intent_text: User's natural language input
        memory_slice: Retrieved memory context
        history: Conversation history
        domain: Domain identifier for entity lookup (default: "home")

    Returns:
        Dict with keys: intent, slots, confidence
    """
    text = intent_text or ""
    slots: Dict[str, Any] = {}
    registry = get_registry()

    # 1. Extract room/space slots from domain configuration
    rooms = registry.get_entities(domain, "rooms") or registry.get_entities(domain, "spaces")
    for room_entity in rooms:
        name = room_entity.get("name", "")
        room_id = room_entity.get("id", "")
        aliases = room_entity.get("aliases", [])

        # Check if room name or any alias appears in text
        if name in text or any(alias in text for alias in aliases):
            slots["room"] = room_id
            break

    # 2. Extract intent from action keywords
    actions = registry.get_entities(domain, "actions")
    for action_entity in actions:
        keywords = action_entity.get("keywords", [])
        intent_type = action_entity.get("intent", "")

        if any(kw in text for kw in keywords):
            # Determine device type if mentioned
            devices = registry.get_entities(domain, "devices")
            for device_entity in devices:
                device_name = device_entity.get("name", "")
                device_id = device_entity.get("id", "")
                device_aliases = device_entity.get("aliases", [])

                if device_name in text or any(alias in text for alias in device_aliases):
                    slots["device"] = device_id
                    # Construct intent like "turn_on_light" or "measure_blood_pressure"
                    return {
                        "intent": f"{intent_type}_{device_id}" if intent_type else f"operate_{device_id}",
                        "slots": slots,
                        "confidence": 0.8
                    }

            # If no device found, return generic intent
            return {
                "intent": intent_type or "unknown",
                "slots": slots,
                "confidence": 0.7
            }

    # 3. Fallback for unknown intent
    return {"intent": "unknown", "slots": slots, "confidence": 0.4}
