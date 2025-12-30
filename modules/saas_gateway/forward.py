from __future__ import annotations

import uuid
from typing import Dict, Mapping, Optional

from modules.saas_gateway.auth import normalize_auth_headers
from modules.saas_gateway.signing import build_signature_headers


def _get_header(headers: Mapping[str, str], name: str) -> Optional[str]:
    want = name.lower()
    for key, val in headers.items():
        if key.lower() == want:
            return val
    return None


def ensure_request_id(headers: Mapping[str, str], request_id: Optional[str] = None) -> str:
    existing = _get_header(headers, "x-request-id")
    if existing:
        return existing
    rid = str(request_id or f"req_{uuid.uuid4().hex}")
    return rid


def prepare_forward_headers(
    *,
    headers: Mapping[str, str],
    internal_jwt: str,
    tenant_id: str,
    request_id: Optional[str],
    api_key_id: Optional[str] = None,
    signing_secret: Optional[str] = None,
    path: Optional[str] = None,
    body: Optional[bytes] = None,
    keep_public_auth: bool = False,
) -> Dict[str, str]:
    """Build headers for gateway → data plane forwarding."""
    out = dict(headers)
    if not keep_public_auth:
        out.pop("Authorization", None)
        out.pop("authorization", None)
    out = normalize_auth_headers(out, override_token=internal_jwt)
    out["X-Tenant-ID"] = str(tenant_id)
    if api_key_id:
        out["X-API-Key-Id"] = str(api_key_id)
    rid = ensure_request_id(out, request_id)
    out["X-Request-ID"] = rid
    if signing_secret:
        if not path:
            raise ValueError("path is required when signing_secret is set")
        sig_headers = build_signature_headers(secret=signing_secret, path=path, body=(body or b""))
        out.update(sig_headers)
    return out


__all__ = [
    "prepare_forward_headers",
    "ensure_request_id",
]
