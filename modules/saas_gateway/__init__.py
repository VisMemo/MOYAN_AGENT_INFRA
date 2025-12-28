"""SaaS gateway helpers (request usage reporting)."""

from modules.saas_gateway.auth import normalize_auth_headers
from modules.saas_gateway.signing import build_signature_headers, sign_request_payload
from modules.saas_gateway.forward import ensure_request_id, prepare_forward_headers
from modules.saas_gateway.usage import (
    UsageRequestConfig,
    UsageRequestMiddleware,
    HttpUsageEventEmitter,
    build_request_usage_event,
)

__all__ = [
    "UsageRequestConfig",
    "UsageRequestMiddleware",
    "HttpUsageEventEmitter",
    "build_request_usage_event",
    "normalize_auth_headers",
    "build_signature_headers",
    "sign_request_payload",
    "prepare_forward_headers",
    "ensure_request_id",
]
