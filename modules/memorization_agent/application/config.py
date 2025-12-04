from __future__ import annotations

"""
Config loader for Memorization Agent.

Responsibilities:
- Load YAML config (memorization.config.yaml) with env expansion
- Provide a single source of truth for processing_config (JSON)

Notes:
- processing_config is unified to modules/memorization_agent/config/processing_config.json
  You may override with env MEMA_PROCESSING_CONFIG.
- For backward compatibility, if a legacy configs/processing_config.json is found and
  MEMA_PROCESSING_CONFIG is unset, we will still prefer the module-local config and ignore
  the legacy one. This keeps behavior stable and avoids drift.
"""

from typing import Any, Dict, List
import os
import yaml
import json
import warnings

from hydra import compose, initialize_config_dir
from hydra.core.global_hydra import GlobalHydra
from omegaconf import OmegaConf

from modules.memorization_agent.application.services.routing import (
    build_routing_context,
)

os.environ.setdefault("ALBUMENTATIONS_DISABLE_VERSION_CHECK", "1")
os.environ.setdefault("ORT_LOGGING_LEVEL", "ERROR")
os.environ.setdefault("INSIGHTFACE_SUPPRESS_VERBOSE", "1")

# Silence Albumentations online version check warnings
try:
    warnings.filterwarnings("ignore", category=UserWarning, module=r"albumentations.*")
except Exception:
    pass

os.environ.setdefault("ALBUMENTATIONS_DISABLE_VERSION_CHECK", "1")
os.environ.setdefault("ORT_LOGGING_LEVEL", "ERROR")
os.environ.setdefault("INSIGHTFACE_SUPPRESS_VERBOSE", "1")

_PROC_CFG_CACHE: Dict[str, Any] | None = None


DEFAULT_CONFIG_PATH = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "config", "memorization.config.yaml")
)
HYDRA_CONFIG_DIR = os.path.abspath(
    os.path.join(os.path.dirname(__file__), "..", "config", "hydra")
)


def _env_flag(name: str, default: bool = False) -> bool:
    raw = os.getenv(name)
    if raw is None:
        return default
    return raw.strip().lower() in {"1", "true", "yes", "on"}


def _load_yaml_with_env(path: str) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {}
    raw = open(path, "r", encoding="utf-8").read()
    expanded = os.path.expandvars(raw)
    data = yaml.safe_load(expanded) or {}
    return data if isinstance(data, dict) else {}


def _apply_overrides(base: Dict[str, Any], overrides: List[str] | None) -> Dict[str, Any]:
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
    if not os.path.isdir(HYDRA_CONFIG_DIR):
        return {}
    try:
        gh = GlobalHydra.instance()
        if gh.is_initialized():
            gh.clear()
        with initialize_config_dir(HYDRA_CONFIG_DIR, version_base=None):
            cfg = compose(config_name="defaults", overrides=list(overrides or []))
        return OmegaConf.to_container(cfg, resolve=True)  # type: ignore[return-value]
    except Exception:
        return {}


def _ensure_defaults(data: Dict[str, Any]) -> Dict[str, Any]:
    data.setdefault("pipeline", {})
    data.setdefault("routing", {})
    data.setdefault("memory", {})
    return data


def load_memorization_config(
    path: str | None = None,
    overrides: List[str] | None = None,
    use_hydra: bool | None = None,
) -> Dict[str, Any]:
    """Load memorization config (Hydra optional) as plain dict.

    - `USE_HYDRA_CONFIG=1` 或 `use_hydra=True` 启用 Hydra compose from `config/hydra`.
    - 失败回退到原始 YAML + env 展开；始终返回 dict。
    """

    p = path or DEFAULT_CONFIG_PATH
    hydra_enabled = use_hydra if use_hydra is not None else _env_flag("USE_HYDRA_CONFIG")
    try:
        if hydra_enabled:
            hydra_cfg = _load_hydra_config(overrides)
            if hydra_cfg:
                return _ensure_defaults(hydra_cfg)
        base = _load_yaml_with_env(p)
        base = _ensure_defaults(base)
        if hydra_enabled:
            return _apply_overrides(base, overrides)
        return base
    except Exception:
        return {}


def build_routing_ctx(cfg: Dict[str, Any], video_path: str) -> Dict[str, Any]:
    """Wrapper to keep backward compatibility with legacy imports."""

    return build_routing_context(cfg, video_path).as_dict()


def get_processing_config() -> Dict[str, Any]:
    """Return processing_config as a dict (single source of truth).

    Priority:
    1) Env MEMA_PROCESSING_CONFIG if set
    2) modules/memorization_agent/config/processing_config.json (module-local)
    (Legacy path configs/processing_config.json is intentionally ignored to avoid drift.)
    """
    global _PROC_CFG_CACHE
    if _PROC_CFG_CACHE is not None:
        return _PROC_CFG_CACHE
    # Env override
    env_path = os.getenv("MEMA_PROCESSING_CONFIG")
    candidates: List[str] = []
    if env_path:
        candidates.append(env_path)
    # module-local default
    module_default = os.path.abspath(
        os.path.join(os.path.dirname(__file__), "..", "config", "processing_config.json")
    )
    candidates.append(module_default)
    # Try in order
    for p in candidates:
        try:
            if p and os.path.exists(p):
                with open(p, "r", encoding="utf-8") as f:
                    _PROC_CFG_CACHE = json.load(f) or {}
                return _PROC_CFG_CACHE
        except Exception:
            continue
    _PROC_CFG_CACHE = {}
    return _PROC_CFG_CACHE


class ConfigManager:
    """
    统一配置管理器：规范配置读取优先级与默认行为。

    优先级（从高到低）：
    1. routing_ctx - 运行时动态覆盖（CLI/API传入）
    2. memorization.config.yaml - 模块配置文件
    3. processing_config.json - 处理相关配置
    4. environment variables - 环境变量
    5. hardcoded defaults - 硬编码默认值（最低优先级）
    """

    def __init__(self, cfg: Dict[str, Any] | None = None, routing_ctx: Dict[str, Any] | None = None):
        """初始化配置管理器。

        Args:
            cfg: 从memorization.config.yaml加载的配置，如果为None则自动加载
            routing_ctx: 运行时上下文（来自build_routing_ctx）
        """
        self._cfg = cfg if cfg is not None else load_memorization_config()
        self._routing_ctx = routing_ctx or {}

    def get(self, key_path: str, default: Any = None, ctx: Dict[str, Any] | None = None) -> Any:
        """
        按路径获取配置值，支持分层配置。

        优先级（从高到低）：
        1. routing_ctx/ctx - 运行时动态覆盖
        2. 环境变量 - MEMA_*
        3. memorization.config.yaml - 模块配置
        4. processing_config.json - 处理配置
        5. 默认值

        Args:
            key_path: 配置路径，如 'pipeline.streaming.fps' 或 'llm_semantic.max_concurrent'
            default: 默认值
            ctx: 可选的运行时上下文，覆盖routing_ctx

        Returns:
            配置值或默认值
        """
        # 解析路径
        parts = key_path.split('.')
        if len(parts) < 1:
            return default

        # 1. 优先从routing_ctx/ctx读取
        if ctx is None:
            ctx = self._routing_ctx
        if ctx:
            # 检查嵌套路径（如llm_semantic.max_concurrent）
            temp = ctx
            found = True
            for part in parts:
                if isinstance(temp, dict) and part in temp:
                    temp = temp[part]
                else:
                    found = False
                    break
            if found:
                return temp

        # 2. 从环境变量读取（高于配置文件）
        env_key = f"MEMA_{key_path.upper().replace('.', '_')}"
        env_value = os.getenv(env_key)
        if env_value is not None:
            # 尝试类型转换
            try:
                if default is not None:
                    if isinstance(default, bool):
                        return env_value.lower() in ('true', '1', 'yes', 'on')
                    elif isinstance(default, int):
                        return int(env_value)
                    elif isinstance(default, float):
                        return float(env_value)
                    elif isinstance(default, list):
                        return env_value.split(',')
                return env_value
            except Exception:
                return env_value

        # 3. 从memorization.config.yaml读取
        value = self._get_nested(self._cfg, parts)
        if value is not None:
            return value

        # 4. 从processing_config.json读取（仅处理相关配置）
        proc_cfg = get_processing_config()
        # 特殊处理：processing_config中的key直接映射
        if len(parts) == 1 and parts[0] in proc_cfg:
            return proc_cfg.get(parts[0], default)
        # 嵌套路径查找
        value = self._get_nested(proc_cfg, parts)
        if value is not None:
            return value

        # 5. 返回默认值
        return default

    def _get_nested(self, data: Dict[str, Any], parts: List[str]) -> Any:
        """从嵌套字典中按路径获取值。"""
        temp = data
        for part in parts:
            if isinstance(temp, dict) and part in temp:
                temp = temp[part]
            else:
                return None
        return temp

    def get_int(self, key_path: str, default: int | None = None) -> int | None:
        """获取整数配置。"""
        value = self.get(key_path, default)
        if value is None:
            return default
        try:
            return int(value)
        except (ValueError, TypeError):
            return default

    def get_float(self, key_path: str, default: float | None = None) -> float | None:
        """获取浮点配置。"""
        value = self.get(key_path, default)
        if value is None:
            return default
        try:
            return float(value)
        except (ValueError, TypeError):
            return default

    def get_bool(self, key_path: str, default: bool | None = None) -> bool | None:
        """获取布尔配置。"""
        value = self.get(key_path, default)
        if value is None:
            return default
        if isinstance(value, bool):
            return value
        if isinstance(value, str):
            return value.lower() in ('true', '1', 'yes', 'on')
        return bool(value)

    def get_str(self, key_path: str, default: str | None = None) -> str | None:
        """获取字符串配置。"""
        value = self.get(key_path, default)
        return str(value) if value is not None else default

    def get_list(self, key_path: str, default: list | None = None) -> list | None:
        """获取列表配置。"""
        value = self.get(key_path, default)
        if value is None:
            return default
        if isinstance(value, list):
            return value
        if isinstance(value, str):
            return value.split(',')
        return list(value) if value is not None else default
