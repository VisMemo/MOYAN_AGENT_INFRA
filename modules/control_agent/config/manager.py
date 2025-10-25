from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional
import json

from .loader import ControlAgentConfig, load_config


def _parse_from_path(path: Path) -> Dict[str, Any]:
    suffix = path.suffix.lower()
    text = path.read_text(encoding="utf-8")
    if suffix in (".yaml", ".yml"):
        import yaml  # type: ignore

        data = yaml.safe_load(text)
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise ValueError("YAML root must be a mapping")
        return data
    if suffix == ".toml":
        try:
            import tomllib  # py311+
        except Exception as e:  # pragma: no cover - fallback
            raise RuntimeError("tomllib not available for TOML parsing") from e
        data = tomllib.loads(text)
        if data is None:
            return {}
        if not isinstance(data, dict):
            raise ValueError("TOML root must be a table")
        return data
    # default json
    data = json.loads(text)
    if data is None:
        return {}
    if not isinstance(data, dict):
        raise ValueError("JSON root must be an object")
    return data


@dataclass
class ConfigManager:
    current: ControlAgentConfig = field(default_factory=lambda: load_config({}))
    source_path: Optional[Path] = None

    def load_from_path(self, path: str | Path) -> ControlAgentConfig:
        p = Path(path)
        if not p.exists():
            raise FileNotFoundError(str(p))
        data = _parse_from_path(p)
        self.current = load_config(data)
        self.source_path = p
        return self.current

    def reload(self) -> bool:
        if not self.source_path:
            return False
        try:
            data = _parse_from_path(self.source_path)
            if not isinstance(data, dict) or len(data) == 0:
                # treat empty or non-mapping as invalid for reload
                return False
            known = {"router", "session", "tail", "retrieval", "llm_profiles", "mode_policy_overrides", "execution", "observability"}
            if not any(k in data for k in known):
                return False
            self.current = load_config(data)
            return True
        except Exception:
            # keep old config, report failure to caller
            return False

    def merge_override(self, override: Dict[str, Any]) -> ControlAgentConfig:
        base = self.current
        # Shallow merge for known top-level sections
        for key in ("router", "session", "tail", "retrieval", "llm_profiles", "mode_policy_overrides", "execution", "observability"):
            if key in override and isinstance(getattr(base, key), dict):
                getattr(base, key).update(override[key] or {})
        self.current = load_config({
            "router": base.router,
            "session": base.session,
            "tail": base.tail,
            "retrieval": base.retrieval,
            "llm_profiles": base.llm_profiles,
            "mode_policy_overrides": base.mode_policy_overrides,
            "execution": base.execution,
            "observability": base.observability,
        })
        return self.current
