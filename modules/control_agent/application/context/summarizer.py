from __future__ import annotations

from typing import Any, Dict, List, Optional


def _device_from_target(target: str) -> str:
    if not isinstance(target, str) or not target:
        return "none"
    return target.split(".", 1)[0]


def build_state_snapshot(
    *,
    plan: Any,
    exec_results: Optional[List[Any]] = None,
    prev_snapshot: Optional[Dict[str, Any]] = None,
    policy: Optional[Any] = None,
    requires_confirmation: bool = False,
) -> Dict[str, Any]:
    """Deterministic summary of recent state to be used in anchor snapshot.

    - Aggregates per-device success/failure counts and last_action (by plan order)
    - Carries forward previous preferences if present
    - Avoids timestamps or non-deterministic fields
    """
    # last_plan (limit outside; builder trims by bytes later)
    last_plan: List[Dict[str, str]] = []
    for a in getattr(plan, "actions", [])[:10]:  # cap internally
        last_plan.append({"name": getattr(a, "name", ""), "target": getattr(a, "target", "")})

    # aggregate exec results per device
    per_device: Dict[str, Dict[str, Any]] = {}
    if isinstance(exec_results, list):
        for r in exec_results:
            device: Optional[str] = None
            # 1) Prefer mapping by action_id → plan target
            rid = getattr(r, "action_id", None)
            if rid is not None:
                for a in getattr(plan, "actions", []):
                    if rid == getattr(a, "action_id", None):
                        device = _device_from_target(getattr(a, "target", ""))
                        break
            # 2) Fallback to result.target
            if not device:
                rtgt = getattr(r, "target", "")
                if rtgt:
                    device = _device_from_target(rtgt)
            # 3) Fallback to raw.target
            if not device:
                raw = getattr(r, "raw", {}) or {}
                if isinstance(raw, dict) and raw.get("target"):
                    device = _device_from_target(raw.get("target", ""))
            device = device or "none"
            stat = per_device.setdefault(device, {"device": device, "success": 0, "failure": 0, "last_action": None})
            status = getattr(r, "status", "")
            if status == "success":
                stat["success"] += 1
            else:
                stat["failure"] += 1
            # last_action will be filled from plan order below for determinism

    # fill last_action deterministically by plan order
    for a in getattr(plan, "actions", []):
        device = _device_from_target(getattr(a, "target", ""))
        entry = per_device.setdefault(device, {"device": device, "success": 0, "failure": 0, "last_action": None})
        if entry["last_action"] is None:
            entry["last_action"] = getattr(a, "name", "")

    devices_list = list(per_device.values())
    devices_list.sort(key=lambda x: x["device"])  # deterministic ordering

    snapshot: Dict[str, Any] = {
        "policy": {"tail_history_n": getattr(policy, "tail_history_n", 4) if policy else 4},
        "last_plan": last_plan,
        "risk": {"requires_confirmation": bool(requires_confirmation)},
        "devices": devices_list,
    }
    # carry forward preferences deterministically
    if prev_snapshot and isinstance(prev_snapshot, dict) and "preferences" in prev_snapshot:
        snapshot["preferences"] = prev_snapshot.get("preferences", {})
    return snapshot
