from __future__ import annotations

from typing import Dict, Mapping, Optional


def _get_header(headers: Mapping[str, str], name: str) -> Optional[str]:
    want = name.lower()
    for key, val in headers.items():
        if key.lower() == want:
            return val
    return None


def _extract_bearer_token(value: str) -> Optional[str]:
    raw = str(value or "").strip()
    if not raw:
        return None
    parts = raw.split()
    if len(parts) == 2 and parts[0].lower() == "bearer":
        return parts[1].strip() or None
    return None


def normalize_auth_headers(
    headers: Mapping[str, str],
    *,
    target_header: str = "X-API-Token",
    source_header: str = "Authorization",
    override_token: Optional[str] = None,
) -> Dict[str, str]:
    """Normalize auth headers for the data plane.

    - If override_token is provided, always set target_header.
    - Otherwise, if target_header already exists (case-insensitive), keep it.
    - Else, map Bearer token from source_header into target_header.
    """
    out = dict(headers)
    if override_token:
        for key in list(out.keys()):
            if key.lower() == target_header.lower():
                out.pop(key, None)
        out[target_header] = str(override_token)
        return out
    if _get_header(out, target_header):
        return out
    token = _extract_bearer_token(_get_header(out, source_header) or "")
    if token:
        out[target_header] = token
    return out


__all__ = [
    "normalize_auth_headers",
]
