"""
Device Control JSON Schema Definition

This schema enforces strict structure for LLM-generated device control plans.
Used with response_format parameter to guarantee valid JSON output.

Based on Action dataclass from control_agent.domain.entities
"""

from typing import Any, Dict

# JSON Schema for device control actions
DEVICE_CONTROL_SCHEMA: Dict[str, Any] = {
    "type": "object",
    "description": "LLM generated device control plan complying with smart-home action contract",
    "properties": {
        "actions": {
            "type": "array",
            "description": "List of device control actions to execute in sequence or parallel",
            "items": {
                "type": "object",
                "properties": {
                    "name": {
                        "type": "string",
                        "enum": [
                            # 基础控制
                            "turn_on",
                            "turn_off",
                            "toggle",
                            # 锁具控制
                            "lock",
                            "unlock",
                            # 亮度/温度调节
                            "adjust_brightness",
                            "set_brightness",
                            "set_temperature",
                            "set_color",
                            # 窗帘控制
                            "open_curtain",
                            "close_curtain",
                            "set_curtain_position",
                            # 音量控制
                            "set_volume",
                            "play",
                            "pause",
                            "stop",
                            # 摄像头控制
                            "start_recording",
                            "stop_recording",
                            "take_snapshot",
                            # 空调控制
                            "set_mode",
                            "set_fan_speed",
                        ],
                        "description": "Action to perform on the device"
                    },
                    "target": {
                        "type": "string",
                        "description": "Device identifier in format: device_type.location (e.g., light.living_room, lock.front_door)"
                    },
                    "params": {
                        "type": "object",
                        "description": "Optional parameters for the action (e.g., brightness: 80)",
                        "additionalProperties": {
                            "oneOf": [
                                {"type": "string"},
                                {"type": "number"},
                                {"type": "integer"},
                                {"type": "boolean"},
                                {"type": "object"},
                                {"type": "array"}
                            ]
                        }
                    },
                    "layer": {
                        "type": "integer",
                        "description": "Execution layer: 0=execute first, 1=execute after layer 0 completes, etc. Use for sequential dependencies.",
                        "minimum": 0,
                        "maximum": 10,
                        "default": 0
                    },
                    "timeout_ms": {
                        "type": "integer",
                        "description": "Timeout for this action in milliseconds",
                        "minimum": 100,
                        "maximum": 60000,
                        "default": 3000
                    },
                    "description": {
                        "type": "string",
                        "description": "Human-readable description of what this action does (optional)",
                        "maxLength": 200
                    }
                },
                "required": ["name", "target"],
                "additionalProperties": False
            },
            "minItems": 1,
            "maxItems": 20
        }
    },
    "required": ["actions"],
    "additionalProperties": False
}


# Response format configuration for LiteLLM
DEVICE_CONTROL_RESPONSE_FORMAT: Dict[str, Any] = {
    "type": "json_schema",
    "json_schema": {
        "name": "device_control_plan",
        "description": "Structured device control plan with actions",
        "strict": True,  # 严格模式：强制LLM完全遵守schema
        "schema": DEVICE_CONTROL_SCHEMA
    }
}


def validate_device_control_response(data: Dict[str, Any]) -> bool:
    """
    Validate if response matches DEVICE_CONTROL_SCHEMA
    
    Args:
        data: Parsed JSON response from LLM
        
    Returns:
        True if valid, False otherwise
    """
    if not isinstance(data, dict):
        return False
    
    if "actions" not in data:
        return False
    
    actions = data["actions"]
    if not isinstance(actions, list) or len(actions) == 0:
        return False
    
    for action in actions:
        if not isinstance(action, dict):
            return False
        
        # Required fields
        if "name" not in action or "target" not in action:
            return False
        
        if not isinstance(action["name"], str) or not isinstance(action["target"], str):
            return False
    
    return True


# Example valid response for documentation
EXAMPLE_VALID_RESPONSE = {
    "actions": [
        {
            "name": "turn_on",
            "target": "light.living_room",
            "params": {"brightness": 80},
            "layer": 0,
            "timeout_ms": 3000,
            "description": "Turn on living room light to 80% brightness"
        },
        {
            "name": "lock",
            "target": "lock.front_door",
            "layer": 1,
            "timeout_ms": 5000,
            "description": "Lock the front door after lights are on"
        }
    ]
}


# Example invalid response (what we want to PREVENT)
EXAMPLE_INVALID_RESPONSE = {
    "steps": ["走到客厅", "打开开关", "锁门"],  # ❌ Wrong structure
    "tasks": [  # ❌ Wrong key name
        {"action": "开灯", "location": "客厅"}  # ❌ Wrong field names
    ]
}
