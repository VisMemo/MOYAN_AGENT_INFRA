from __future__ import annotations

import logging
import os
from typing import Any, Dict

_logger = logging.getLogger(__name__)
_WARNED: set[str] = set()


def _warn_once(key: str, message: str) -> None:
    if key in _WARNED:
        return
    _WARNED.add(key)
    _logger.warning(message)


def resolve_memory_api_url(cfg: Dict[str, Any] | None = None) -> str | None:
    """Resolve Memory Graph API base URL with deprecation warnings.

    Preference order:
    1) MEMA_MEMORY_API_URL (new)
    2) MEMA_MEMORY_API_BASE (legacy)
    3) MEMA_MEMORY_BASE_URL (legacy, shared with vector writes)
    4) config memory.api_url (new)
    5) config memory.base_url (legacy)
    """
    env_api_url = os.getenv("MEMA_MEMORY_API_URL", "").strip()
    if env_api_url:
        return env_api_url
    env_api_base = os.getenv("MEMA_MEMORY_API_BASE", "").strip()
    if env_api_base:
        _warn_once("MEMA_MEMORY_API_BASE", "MEMA_MEMORY_API_BASE is deprecated; use MEMA_MEMORY_API_URL.")
        return env_api_base
    env_base_url = os.getenv("MEMA_MEMORY_BASE_URL", "").strip()
    if env_base_url:
        _warn_once("MEMA_MEMORY_BASE_URL", "MEMA_MEMORY_BASE_URL is deprecated for graph API; use MEMA_MEMORY_API_URL.")
        return env_base_url

    memory_cfg = (cfg or {}).get("memory", {}) or {}
    api_url = memory_cfg.get("api_url")
    if api_url:
        return str(api_url)
    base_url = memory_cfg.get("base_url")
    if base_url:
        _warn_once("memory.base_url", "memory.base_url is deprecated for graph API; use memory.api_url.")
        return str(base_url)
    return None


def require_memory_api_url(cfg: Dict[str, Any] | None = None) -> str:
    url = resolve_memory_api_url(cfg)
    if not url:
        raise RuntimeError("MEMA_MEMORY_API_URL_required")
    return url
