from __future__ import annotations

from typing import Any, Dict, List, Optional
import json

from control_agent.domain.models import ExecutionPlan, Action


def _extract_json(text: str) -> Optional[Dict[str, Any]]:
    """
    Extract JSON from LLM response.
    
    Strategies:
    1. Direct parse (for well-behaved LLMs with JSON Schema support)
    2. Find first {...} block (for LLMs that add explanations)
    3. Find JSON after markdown code fence (for verbose LLMs)
    """
    # Strategy 0: Prefer explicit markers <<JSON>> ... <<END>> if present
    try:
        if isinstance(text, str) and "<<JSON>>" in text and "<<END>>" in text:
            start = text.find("<<JSON>>") + len("<<JSON>>")
            end = text.rfind("<<END>>")
            if end > start:
                payload = text[start:end].strip()
                return json.loads(payload)
    except Exception:
        pass

    # Strategy 1: Direct parse (raw string is a JSON object)
    try:
        return json.loads(text)
    except Exception:
        pass
    
    # Strategy 2: Extract from markdown code fence
    # Look for ```json ... ``` or ``` ... ```
    import re
    code_fence_pattern = r'```(?:json)?\s*(\{.*?\})\s*```'
    matches = re.findall(code_fence_pattern, text, re.DOTALL)
    if matches:
        try:
            return json.loads(matches[0])
        except Exception:
            pass
    
    # Strategy 3: Find first complete JSON object {...}
    # This handles cases where LLM adds explanation before/after JSON
    try:
        start = text.find("{")
        if start >= 0:
            # Find matching closing brace
            depth = 0
            for i in range(start, len(text)):
                if text[i] == "{":
                    depth += 1
                elif text[i] == "}":
                    depth -= 1
                    if depth == 0:
                        json_str = text[start : i + 1]
                        return json.loads(json_str)
    except Exception:
        pass
    
    # Strategy 4: Last resort - find any {...} and try parse
    try:
        start = text.find("{")
        end = text.rfind("}")
        if start >= 0 and end > start:
            return json.loads(text[start : end + 1])
    except Exception:
        pass
    
    return None


def plan_from_llm_response(resp: Dict[str, Any]) -> Optional[ExecutionPlan]:
    """
    Parse LLM response to ExecutionPlan.
    
    With JSON Schema enforcement (DEVICE_CONTROL_RESPONSE_FORMAT with strict=True),
    the response is GUARANTEED to match the schema:
    - data["actions"] exists and is a non-empty array
    - Each action has required fields: "name" and "target"
    - All fields match their type/enum constraints
    
    This function is now simpler and more reliable.
    """
    data = None

    parsed_payload = resp.get("parsed")
    if isinstance(parsed_payload, str):
        try:
            parsed_payload = json.loads(parsed_payload)
        except Exception:
            parsed_payload = None

    if isinstance(parsed_payload, dict):
        data = parsed_payload
    elif isinstance(parsed_payload, list):
        data = {"actions": parsed_payload}

    if data is None:
        content = str(resp.get("content", "") or resp.get("text", ""))
        print(f"🔍 DEBUG [plan_from_llm_response]: Raw LLM response content:\n{content[:500]}")
        data = _extract_json(content)
    else:
        print("🔍 DEBUG [plan_from_llm_response]: Using parsed payload from adapter")
    
    # With JSON Schema, data should always be valid dict
    if not isinstance(data, dict):
        print(f"⚠️  WARNING: LLM returned invalid JSON despite schema constraint")
        return None
    
    # With JSON Schema, "actions" key is guaranteed to exist
    actions_raw = data.get("actions")
    if not isinstance(actions_raw, list) or not actions_raw:
        print(f"⚠️  WARNING: LLM returned empty actions array despite schema constraint")
        return None
    
    actions: List[Action] = []
    for idx, item in enumerate(actions_raw, start=1):
        # With JSON Schema, item is guaranteed to be dict with required fields
        if not isinstance(item, dict):
            print(f"⚠️  WARNING: Action {idx} is not a dict despite schema constraint")
            continue
        
        # With JSON Schema, name and target are guaranteed to exist
        name = str(item.get("name", ""))
        target = str(item.get("target", ""))
        
        # Schema ensures name is one of the enum values and target matches pattern
        if not name or not target:
            print(f"⚠️  WARNING: Action {idx} missing required fields despite schema constraint")
            continue
        
        actions.append(
            Action(
                action_id=f"a{idx}",
                name=name,
                target=target,
                layer=int(item.get("layer", 0)),
                timeout_ms=max(1000, int(item.get("timeout_ms", 3000))),
                retry_max_attempts=2,  # Default retry attempts
                params=item.get("params", {}),
                description=item.get("description", ""),
                category=item.get("category", "device"),
            )
        )
    
    if not actions:
        print(f"⚠️  WARNING: No valid actions parsed despite schema constraint")
        return None
    
    return ExecutionPlan(
        plan_id="plan-llm-schema",  # Updated to reflect JSON Schema source
        actions=actions, 
        metadata={"source": "llm_json_schema"}
    )


async def repair_llm_json(llm: Any, schema: Dict[str, Any], original_text: str) -> Optional[ExecutionPlan]:
    """
    One-shot self-repair: ask the model to rewrite strictly as JSON between markers.
    Keep logic minimal: single retry, same schema, no extra tooling.
    """
    try:
        schema_text = json.dumps(schema, ensure_ascii=False, indent=2)
        messages: List[Dict[str, Any]] = [
            {
                "role": "system",
                "content": (
                    "你上次的输出不是严格的JSON。请仅返回一个JSON对象，"
                    "并且把它放在 <<JSON>> 与 <<END>> 之间。不允许有任何解释或多余文本。\n\n"
                    "请严格遵循下列JSON Schema：\n" + schema_text
                ),
            },
            {
                "role": "user",
                "content": (
                    "这是你上次的原始输出，请你修复为严格JSON：\n\n" + original_text
                ),
            },
        ]

        # Reuse the same schema response_format to aid formatting
        response_format = {
            "type": "json_schema",
            "json_schema": {
                "name": "device_control_plan",
                "description": "Structured device control plan with actions",
                "strict": True,
                "schema": schema,
            },
        }

        resp = await llm.chat(messages, tools=None, response_format=response_format)  # type: ignore[arg-type]
        plan = plan_from_llm_response(resp)
        return plan
    except Exception as e:
        print(f"⚠️  JSON repair failed: {e}")
        return None


def reconcile_and_augment_plan(intent_text: str, plan: ExecutionPlan) -> ExecutionPlan:
    text = intent_text or ""
    lowered = text.lower()
    contains = lambda ks: any(k in text for k in ks)

    def flip(action: Action, to: str) -> Action:
        action.name = to
        return action

    # Polarity correction for light
    if contains(["关闭", "关掉", "关上", "关"]):
        for a in plan.actions:
            if a.name == "turn_on" and a.target.startswith("light"):
                flip(a, "turn_off")
    if contains(["打开", "开启", "开"]):
        for a in plan.actions:
            # 仅对摄像头进行从关闭到打开的修正，避免与“关灯”语义冲突
            if a.name == "turn_off" and a.target.startswith("camera"):
                flip(a, "turn_on")

    # Augment missing actions based on keywords (very conservative)
    names = { (a.name, a.target.split(".")[0]) for a in plan.actions }
    def add_action(name: str, device: str):
        plan.actions.append(Action(action_id=f"a{len(plan.actions)+1}", name=name, target=f"{device}.default"))

    if contains(["锁门", "上锁", "锁上", "锁"]):
        if ("lock", "lock") not in names:
            add_action("lock", "lock")
    if contains(["摄像头", "相机", "监控"]) and contains(["打开", "开启", "开"]):
        if ("turn_on", "camera") not in names:
            add_action("turn_on", "camera")
    if contains(["摄像头", "相机", "监控"]) and contains(["关闭", "关掉", "关上", "关"]):
        if ("turn_off", "camera") not in names:
            add_action("turn_off", "camera")

    return plan
