from __future__ import annotations

import hashlib
import hmac

from modules.saas_gateway.auth import normalize_auth_headers
from modules.saas_gateway.forward import ensure_request_id, prepare_forward_headers
from modules.saas_gateway.signing import build_signature_headers, sign_request_payload


def test_normalize_auth_headers_maps_bearer() -> None:
    headers = {"authorization": "Bearer tok_123"}
    out = normalize_auth_headers(headers)
    assert out["X-API-Token"] == "tok_123"


def test_normalize_auth_headers_preserves_existing() -> None:
    headers = {"X-API-Token": "internal", "Authorization": "Bearer ignored"}
    out = normalize_auth_headers(headers)
    assert out["X-API-Token"] == "internal"


def test_normalize_auth_headers_override_removes_old_token() -> None:
    headers = {"x-api-token": "public"}
    out = normalize_auth_headers(headers, override_token="internal")
    assert out["X-API-Token"] == "internal"
    assert out.get("x-api-token") is None


def test_build_signature_headers_matches_server_payload() -> None:
    secret = "sigsecret"
    path = "/ingest/dialog/v1"
    body = b'{"x":1}'
    ts = 1700000000
    headers = build_signature_headers(secret=secret, path=path, body=body, ts=ts)
    expected_payload = f"{ts}.{path}".encode() + b"." + body
    expected_sig = hmac.new(secret.encode(), expected_payload, hashlib.sha256).hexdigest()
    assert headers["X-Signature"] == expected_sig
    assert headers["X-Signature-Ts"] == str(ts)
    assert sign_request_payload(secret, ts=ts, path=path, body=body) == expected_sig


def test_prepare_forward_headers_injects_internal_jwt_and_request_id() -> None:
    headers = {"Authorization": "Bearer public"}
    out = prepare_forward_headers(
        headers=headers,
        internal_jwt="internal.jwt",
        tenant_id="t1",
        request_id="req_1",
        api_key_id="k1",
        signing_secret=None,
    )
    assert out["X-API-Token"] == "internal.jwt"
    assert out["X-Tenant-ID"] == "t1"
    assert out["X-API-Key-Id"] == "k1"
    assert out["X-Request-ID"] == "req_1"
    assert "Authorization" not in out


def test_ensure_request_id_uses_existing() -> None:
    headers = {"X-Request-ID": "req_9"}
    rid = ensure_request_id(headers)
    assert rid == "req_9"
