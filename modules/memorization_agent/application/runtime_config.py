from __future__ import annotations

from typing import Any, Dict

_state: Dict[str, Any] = {
    "co_occurs": {
        "time_window_s": 3.0,
        "entity_overlap_only": False,
        "max_pairs_per_clip": 20,
    }
}
_inited = False


def _init_from_yaml_if_needed() -> None:
    global _inited
    if _inited:
        return
    try:
        from modules.memorization_agent.application.config import load_memorization_config

        cfg = load_memorization_config()
        pipe = (cfg.get("pipeline") or {}) if isinstance(cfg.get("pipeline"), dict) else {}
        co = (pipe.get("co_occurs") or {}) if isinstance(pipe.get("co_occurs"), dict) else {}
        set_cooccurs_override(
            time_window_s=float(co.get("time_window_s", _state["co_occurs"]["time_window_s"])),
            entity_overlap_only=bool(co.get("entity_overlap_only", _state["co_occurs"]["entity_overlap_only"])),
            max_pairs_per_clip=int(co.get("max_pairs_per_clip", _state["co_occurs"]["max_pairs_per_clip"])),
        )
    except Exception:
        # keep defaults
        pass
    _inited = True


def get_cooccurs() -> Dict[str, Any]:
    _init_from_yaml_if_needed()
    return dict(_state.get("co_occurs", {}))


def set_cooccurs_override(*, time_window_s: float | None = None, entity_overlap_only: bool | None = None, max_pairs_per_clip: int | None = None) -> None:
    co = _state.setdefault("co_occurs", {})
    if time_window_s is not None:
        try:
            co["time_window_s"] = float(time_window_s)
        except Exception:
            pass
    if entity_overlap_only is not None:
        co["entity_overlap_only"] = bool(entity_overlap_only)
    if max_pairs_per_clip is not None:
        try:
            co["max_pairs_per_clip"] = int(max_pairs_per_clip)
        except Exception:
            pass


def as_dict() -> Dict[str, Any]:
    return {"co_occurs": get_cooccurs()}


def reset_cooccurs_defaults() -> None:
    """Reset co_occurs params to YAML (or hard defaults) — useful for tests."""
    global _inited
    _inited = False
    # re-init from YAML or defaults
    _init_from_yaml_if_needed()
