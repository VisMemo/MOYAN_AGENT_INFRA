from __future__ import annotations

"""PromptPack assembly for stable Prefix messages.

Produces a single deterministic system message composing Base + Mode Overlay.
"""

from typing import Optional, List, Dict

from control_agent.types.policy import PromptPack, ModePolicy
from control_agent.prompts import get_registry


def build_prefix_message(
    *, prompts: PromptPack, policy: ModePolicy, agent_domain: Optional[str]
) -> Dict[str, str]:
    registry = get_registry()

    # Render base system with deterministic placeholders
    workflow_description = (
        "retrieve -> plan -> assess -> (confirm?) -> execute"
    )
    tools_list = sorted(policy.tools)
    tools_description = f"tools={','.join(tools_list)}; tool_choice={policy.tool_choice}"
    domain_knowledge = f"domain={agent_domain or 'default'}"

    try:
        base_txt = registry.render(
            "base.system",
            workflow_description=workflow_description,
            tools_description=tools_description,
            domain_knowledge=domain_knowledge,
        )
    except Exception:
        # Fallback minimal
        base_txt = (
            "System Rules\n"
            f"Workflow: {workflow_description}\n"
            f"Tools: {tools_description}\n"
            f"Domain: {domain_knowledge}"
        )

    # Deterministic overlay sections by mode
    overlay_map = {
        "simple": {
            "overlay": "Do not call tools. Answer concisely in structured form.",
            "response": (
                "Return JSON with keys: answer (string), confidence (number between 0 and 1)."
            ),
            "constraints": "Tool Constraints: none",
        },
        "tool": {
            "overlay": "You MAY call functions. Prefer 1-2 steps. Ask for missing slots first.",
            "response": (
                "If no tool is needed, return JSON with keys: answer, confidence."
            ),
            "constraints": "Tool Constraints: function_calling=allowed, tool_choice=auto",
        },
        "complex": {
            "overlay": (
                "You are a smart home device controller API. You MUST return ONLY valid JSON, no explanations.\n\n"
                "⚠️ CRITICAL RULES:\n"
                "1. Return ONLY JSON, no Chinese text, no English explanations\n"
                "2. Do NOT analyze intent, do NOT explain your reasoning\n"
                "3. Do NOT return human task steps like ['走到客厅', '打开开关']\n"
                "4. Return machine-executable device commands ONLY\n"
                "5. Your entire response must be parseable by json.loads()\n"
            ),
            "response": (
                "⚠️ OUTPUT FORMAT (MANDATORY):\n\n"
                "Return ONLY this JSON structure, NO other text:\n\n"
                "{\n"
                '  "actions": [\n'
                "    {\n"
                '      "name": "turn_on|turn_off|lock|unlock|adjust_brightness|set_temperature|open_curtain|close_curtain",\n'
                '      "target": "device_type.location",\n'
                '      "layer": 0,\n'
                '      "timeout_ms": 3000,\n'
                '      "params": {},\n'
                '      "description": "brief description"\n'
                "    }\n"
                "  ]\n"
                "}\n\n"
                "Plan JSON fields: plan_id, actions[]\n"
                "Available device types: light, camera, lock, thermostat, speaker, curtain, switch\n"
                "Available actions: turn_on, turn_off, lock, unlock, adjust_brightness, set_temperature, "
                "open_curtain, close_curtain, play, stop, start_recording, stop_recording\n\n"
                "✅ CORRECT Examples:\n\n"
                'User: "打开客厅的灯并锁上前门"\n'
                'Response: {"actions": [{"name": "turn_on", "target": "light.living_room", "layer": 0}, '
                '{"name": "lock", "target": "lock.front_door", "layer": 0}]}\n\n'
                'User: "我要出门了，关闭客厅的灯，锁上前门，并打开门口的摄像头"\n'
                'Response: {"actions": [{"name": "turn_off", "target": "light.living_room", "layer": 0}, '
                '{"name": "lock", "target": "lock.front_door", "layer": 0}, '
                '{"name": "turn_on", "target": "camera.front_door", "layer": 0}]}\n\n'
                "❌ WRONG Examples:\n"
                '- "好的，我理解您的请求..." ← NO! Only JSON!\n'
                '- {"steps": ["走到客厅", "打开开关"]} ← NO! Device commands, not human steps!\n'
                "- {'actions': [...]} ← NO! Must use double quotes for JSON!\n\n"
                "Remember: Your response = json.loads(your_response) must succeed!"
            ),
            "constraints": "Tool Constraints: function_calling=allowed, tool_choice=auto",
        },
    }
    overlay_key = (prompts.overlay or "tool").lower()
    mode_cfg = overlay_map.get(overlay_key, overlay_map["tool"])  # default to tool
    overlay_txt = mode_cfg["overlay"].strip()
    response_txt = mode_cfg["response"].strip()
    constraints_txt = mode_cfg["constraints"].strip()

    # Deterministic combined prefix
    prefix_content = (
        "## Base System\n"
        + base_txt.strip()
        + "\n\n"
        + f"## Mode Overlay: {overlay_key}\n"
        + overlay_txt
        + "\n\n## Response Format\n"
        + response_txt
        + "\n\n## Tool Constraints\n"
        + constraints_txt
    )
    return {"role": "system", "content": prefix_content}
