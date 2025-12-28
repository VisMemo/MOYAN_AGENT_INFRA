from __future__ import annotations

import hashlib
import hmac
import time
from typing import Dict, Optional


def sign_request_payload(secret: str, *, ts: int, path: str, body: bytes) -> str:
    payload = f"{int(ts)}.{path}".encode() + b"." + (body or b"")
    return hmac.new(str(secret).encode(), payload, hashlib.sha256).hexdigest()


def build_signature_headers(
    *,
    secret: str,
    path: str,
    body: bytes,
    ts: Optional[int] = None,
    signature_header: str = "X-Signature",
    timestamp_header: str = "X-Signature-Ts",
) -> Dict[str, str]:
    ts_val = int(ts if ts is not None else time.time())
    sig = sign_request_payload(secret, ts=ts_val, path=path, body=body)
    return {
        signature_header: sig,
        timestamp_header: str(ts_val),
    }


__all__ = [
    "sign_request_payload",
    "build_signature_headers",
]
