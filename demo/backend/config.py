"""
Demo backend default configuration.

约定：
- 优先读取环境变量（GLM_API_KEY / ZHIPUAI_API_KEY）；
- 若未设置，则自动解析 `modules/memory/config/.env`；
- 最后才回落到 Demo 默认硬编码，确保用户无需手动输入。
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Dict


def _load_env_from_file() -> Dict[str, str]:
    """Best-effort parse of modules/memory/config/.env (无需依赖 python-dotenv)."""
    env_path = Path(__file__).resolve().parents[2] / "modules" / "memory" / "config" / ".env"
    if not env_path.exists():
        return {}
    parsed: Dict[str, str] = {}
    try:
        for raw in env_path.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, val = line.split("=", 1)
            key = key.strip()
            value = val.strip().strip("'\"")
            if key:
                parsed.setdefault(key, value)
    except Exception:
        # 解析失败直接走默认值
        return {}
    return parsed


_MEMORY_ENV = _load_env_from_file()


def _get_secret(name: str, default: str) -> str:
    """读取顺序：os.environ -> memory/.env -> fallback 默认值。"""
    if os.getenv(name):
        return os.getenv(name, default)
    if name in _MEMORY_ENV:
        return _MEMORY_ENV[name]
    return default


# Agent online by default
DEFAULT_DEMO_AGENT_OFFLINE: bool = False

# LLM provider defaults (GLM / ZhipuAI)
DEFAULT_LLM_PROVIDER: str = "glm"
DEFAULT_GLM_MODEL: str = "glm-4.6"

# API keys：优先来自 env / modules/memory/config/.env，否则使用 Demo 硬编码
_HARDCODED_GLM_KEY = "b6c6eeefb26c4f4bb253cf43a6945fc9.mLi8qkjhLrl5DGoQ"
DEFAULT_GLM_API_KEY: str = _get_secret("GLM_API_KEY", _HARDCODED_GLM_KEY)
DEFAULT_ZHIPUAI_API_KEY: str = _get_secret("ZHIPUAI_API_KEY", DEFAULT_GLM_API_KEY)

# ReAct finalization / streaming timeout (seconds)
DEFAULT_DEMO_AGENT_LLM_TIMEOUT: float = 60.0
