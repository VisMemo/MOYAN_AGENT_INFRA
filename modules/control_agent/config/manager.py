from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, Optional, Iterable, List
import json
import os

from hydra import compose, initialize_config_dir
from hydra.core.global_hydra import GlobalHydra
from omegaconf import OmegaConf

from .loader import ControlAgentConfig, load_config

DEFAULT_CONFIG_PATH = Path(__file__).resolve().parent / "control_agent.yaml"
HYDRA_CONFIG_DIR = Path(__file__).resolve().parent / "hydra"


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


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


def _apply_overrides(base: Dict[str, Any], overrides: Iterable[str] | None) -> Dict[str, Any]:
    if not overrides:
        return base
    try:
        base_conf = OmegaConf.create(base)
        override_conf = OmegaConf.from_dotlist(list(overrides))
        merged = OmegaConf.merge(base_conf, override_conf)
        return OmegaConf.to_container(merged, resolve=False)  # type: ignore[return-value]
    except Exception:
        return base


def _load_hydra_config(overrides: List[str] | None = None) -> Dict[str, Any]:
    if not HYDRA_CONFIG_DIR.exists():
        return {}
    try:
        gh = GlobalHydra.instance()
        if gh.is_initialized():
            gh.clear()
        with initialize_config_dir(str(HYDRA_CONFIG_DIR), version_base=None):
            cfg = compose(config_name="defaults", overrides=list(overrides or []))
        return OmegaConf.to_container(cfg, resolve=True)  # type: ignore[return-value]
    except Exception:
        return {}


def load_config_from_source(
    path: str | Path | None = None,
    *,
    overrides: List[str] | None = None,
    use_hydra: bool | None = None,
) -> ControlAgentConfig:
    """Load ControlAgentConfig from Hydra (optional) or file.

    - `USE_HYDRA_CONFIG=1` 或 `use_hydra=True` 时优先从 `config/hydra/defaults.yaml` 组合；支持 dotlist override。
    - 失败或未启用 Hydra 时，从 YAML/TOML/JSON 路径加载（默认 `control_agent.yaml`）。
    - 始终返回 ControlAgentConfig，保持向后兼容。
    """

    hydra_enabled = use_hydra if use_hydra is not None else _env_flag("USE_HYDRA_CONFIG")
    if hydra_enabled:
        hydra_cfg = _load_hydra_config(overrides)
        if hydra_cfg:
            return load_config(hydra_cfg)

    p = Path(path) if path else DEFAULT_CONFIG_PATH
    base = _parse_from_path(p) if p.exists() else {}
    if hydra_enabled:
        base = _apply_overrides(base, overrides)
    return load_config(base)


@dataclass
class ConfigManager:
    current: ControlAgentConfig = field(default_factory=lambda: load_config({}))
    source_path: Optional[Path] = None

    def load_from_path(
        self,
        path: str | Path | None,
        *,
        overrides: List[str] | None = None,
        use_hydra: bool | None = None,
    ) -> ControlAgentConfig:
        p = Path(path) if path else DEFAULT_CONFIG_PATH
        if path and not p.exists():
            raise FileNotFoundError(str(p))
        self.current = load_config_from_source(p, overrides=overrides, use_hydra=use_hydra)
        self.source_path = p if path else None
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
