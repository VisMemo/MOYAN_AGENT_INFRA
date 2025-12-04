from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Tuple
import logging
import time
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import PlainTextResponse
try:
    from dotenv import load_dotenv  # type: ignore
    import os as _os
    load_dotenv()  # root .env
    # also load module-specific .env with override to ensure keys available
    _MEM_ENV = _os.path.abspath(_os.path.join(_os.path.dirname(__file__), "..", "config", ".env"))
    if _os.path.exists(_MEM_ENV):
        load_dotenv(_MEM_ENV, override=True)
except Exception:
    # dotenv not installed or no .env present; skip silently
    pass
from pydantic import BaseModel, ConfigDict
from modules.memory.application.service import MemoryService, SafetyError
from modules.memory.application.graph_service import GraphService, GraphValidationError
from modules.memory.application.config import load_memory_config
from modules.memory.application.metrics import (
    get_metrics,
    as_prometheus_text,
    record_graph_request,
    add_graph_latency,
    record_ttl_cleanup,
)
from modules.memory.application import runtime_config as rtconf
from modules.memory.contracts.memory_models import MemoryEntry, Edge, SearchFilters
from modules.memory.contracts.graph_models import GraphUpsertRequest, PendingEquiv
from modules.memory.infra.qdrant_store import QdrantStore
from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.infra.equiv_store import EquivStore
from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.infra.audit_store import AuditStore
from urllib.parse import urlparse, urlunparse

MAX_REQUEST_BYTES_FALLBACK = 10 * 1024 * 1024  # 10 MiB
RATE_LIMIT_BURST_FALLBACK = 30
RATE_LIMIT_PER_MINUTE_FALLBACK = 0

logger = logging.getLogger(__name__)

def _as_int(val: Any, default: int) -> int:
    try:
        if isinstance(val, (int, float)):
            return int(val)
        s = str(val).strip()
        if not s or s.startswith("${"):
            return default
        return int(s)
    except Exception:
        return default


def _resolve_env_like_str(val: Any, default: str) -> str:
    try:
        s = str(val).strip()
        if not s or s.startswith("${"):
            return default
        return s
    except Exception:
        return default


def _normalize_neo4j_uri(raw_uri: str, *, default_host: str = "127.0.0.1", default_port: int = 7687) -> Tuple[str, Dict[str, str]]:
    """
    Normalize Neo4j URI for single-node deployments.

    - Force scheme to bolt://
    - Convert localhost/::1 to 127.0.0.1
    - Default or override port to 7687 (rewriting 7474)
    """
    info: Dict[str, str] = {"input": raw_uri or ""}
    try:
        uri = (raw_uri or "").strip()
        if not uri:
            final = f"bolt://{default_host}:{default_port}"
            info.update({"scheme": "bolt", "host": default_host, "port": str(default_port)})
            return final, info
        if "://" not in uri:
            uri = f"bolt://{uri}"
        parsed = urlparse(uri)
        scheme = parsed.scheme.lower() if parsed.scheme else "bolt"
        host = parsed.hostname or default_host
        port = parsed.port or default_port
        if host in ("localhost", "::1"):
            host = default_host
        if port in (None, 0, 7474):
            port = default_port
        info.update({"scheme": "bolt", "host": host, "port": str(port)})
        normalized = urlunparse(("bolt", f"{host}:{port}", "", "", "", ""))
        return normalized, info
    except Exception:
        final = f"bolt://{default_host}:{default_port}"
        info.update({"scheme": "bolt", "host": default_host, "port": str(default_port), "error": "normalize_failed"})
        return final, info


class TenantRateLimiter:
    """Simple token-bucket rate limiter keyed by tenant token/header.

    - Refills continuously based on requests_per_minute.
    - Burst controls max tokens (0 == no burst; all requests denied when rate also 0).
    """

    def __init__(self, requests_per_minute: int, burst: int) -> None:
        self.requests_per_minute = max(0, requests_per_minute)
        self.burst = max(0, burst)
        self._buckets: Dict[str, Tuple[float, float]] = {}

    def allow(self, key: str) -> bool:
        now = time.perf_counter()
        last, tokens = self._buckets.get(key, (now, float(self.burst)))
        # refill tokens based on elapsed time
        if self.requests_per_minute > 0:
            refill_rate_per_sec = self.requests_per_minute / 60.0
            tokens = min(self.burst, tokens + (now - last) * refill_rate_per_sec)
        self._buckets[key] = (now, tokens)
        if tokens < 1.0:
            return False
        self._buckets[key] = (now, tokens - 1.0)
        return True


def create_service() -> MemoryService:
    cfg = load_memory_config()
    vcfg = cfg.get("memory", {}).get("vector_store", {})
    gcfg = cfg.get("memory", {}).get("graph_store", {})
    rcfg = cfg.get("memory", {}).get("reliability", {})

    q_host = os.getenv("QDRANT_HOST") or vcfg.get("host", "127.0.0.1")
    q_port = os.getenv("QDRANT_PORT") or vcfg.get("port", 6333)
    q_api  = os.getenv("QDRANT_API_KEY") or vcfg.get("api_key", "")
    qdr = QdrantStore({
        "host": _resolve_env_like_str(q_host, "127.0.0.1"),
        "port": _as_int(q_port, 6333),
        "api_key": _resolve_env_like_str(q_api, ""),
        "collections": vcfg.get("collections", {"text": "memory_text", "image": "memory_image", "audio": "memory_audio"}),
        "embedding": vcfg.get("embedding", {}),
        "reliability": rcfg,
    })
    n_uri_raw = os.getenv("NEO4J_URI") or gcfg.get("uri", "bolt://127.0.0.1:7687")
    n_uri_norm, uri_meta = _normalize_neo4j_uri(_resolve_env_like_str(n_uri_raw, "bolt://127.0.0.1:7687"))
    n_user = os.getenv("NEO4J_USER") or gcfg.get("user", "neo4j")
    n_pass = os.getenv("NEO4J_PASSWORD") or gcfg.get("password", "password")
    try:
        import logging
        # Silence verbose neo4j driver logs
        logging.getLogger("neo4j").setLevel(logging.WARNING)
        logging.getLogger("neo4j.notifications").setLevel(logging.WARNING)
        # Optional debug line, controlled by env MEMORY_GRAPH_DEBUG
        if str(os.getenv("MEMORY_GRAPH_DEBUG", "")).lower() in ("1", "true", "yes"):  # pragma: no cover
            logging.getLogger(__name__).warning(
                "[GRAPH DEBUG] env_uri=%s final_uri=%s user=%s pwd_set=%s",
                n_uri_raw,
                n_uri_norm,
                _resolve_env_like_str(n_user, "neo4j"),
                bool(_resolve_env_like_str(n_pass, "")),
            )
    except Exception:
        pass
    neo = Neo4jStore({
        "uri": n_uri_norm,
        "user": _resolve_env_like_str(n_user, "neo4j"),
        "password": _resolve_env_like_str(n_pass, "password"),
        "reliability": rcfg,
        "uri_debug": uri_meta,
    })
    audit = AuditStore()
    return MemoryService(qdr, neo, audit)


def _auth_settings() -> dict:
    cfg = load_memory_config()
    api = ((cfg.get("memory", {}) or {}).get("api", {}) or {})
    auth = (api.get("auth") or {}) if isinstance(api.get("auth"), dict) else {}
    token_map = {}
    try:
        tokens_cfg = auth.get("tokens") or []
        if isinstance(tokens_cfg, dict):
            # allow {token: tenant_id} shorthand
            token_map = {str(k): str(v) for k, v in tokens_cfg.items()}
        elif isinstance(tokens_cfg, list):
            for item in tokens_cfg:
                if not isinstance(item, dict):
                    continue
                tok = item.get("token")
                ten = item.get("tenant_id")
                if tok and ten:
                    token_map[str(tok)] = str(ten)
    except Exception:
        token_map = {}
    # env overrides
    try:
        env_enabled = str(os.getenv("MEMORY_API_AUTH_ENABLED", "")).lower()
        if env_enabled in ("true", "1", "yes"):
            auth["enabled"] = True
    except Exception:
        pass
    if os.getenv("MEMORY_API_TOKEN"):
        auth["token"] = os.getenv("MEMORY_API_TOKEN")
    if os.getenv("MEMORY_API_TENANT_ID"):
        auth["tenant_id"] = os.getenv("MEMORY_API_TENANT_ID")
    return {
        "enabled": bool(auth.get("enabled", False)),
        "header": str(auth.get("header", "X-API-Token")),
        "token": str(auth.get("token", "")),
        "tenant_id": str(auth.get("tenant_id", "")),
        "token_map": token_map,
    }


def _api_limits() -> dict:
    cfg = load_memory_config()
    api = ((cfg.get("memory", {}) or {}).get("api", {}) or {})
    limits = (api.get("limits") or {}) if isinstance(api.get("limits"), dict) else {}
    env_bytes = os.getenv("MEMORY_API_MAX_REQUEST_BYTES")
    env_rate = os.getenv("MEMORY_API_RATE_LIMIT_PER_MINUTE")
    env_burst = os.getenv("MEMORY_API_RATE_LIMIT_BURST")
    enabled_env = os.getenv("MEMORY_API_RATE_LIMIT_ENABLED")
    try:
        max_bytes = int(env_bytes) if env_bytes not in (None, "", "${MEMORY_API_MAX_REQUEST_BYTES}") else int(
            limits.get("max_request_bytes", MAX_REQUEST_BYTES_FALLBACK)
        )
    except Exception:
        max_bytes = MAX_REQUEST_BYTES_FALLBACK
    try:
        per_min = int(env_rate) if env_rate not in (None, "", "${MEMORY_API_RATE_LIMIT_PER_MINUTE}") else int(
            limits.get("requests_per_minute", RATE_LIMIT_PER_MINUTE_FALLBACK)
        )
    except Exception:
        per_min = RATE_LIMIT_PER_MINUTE_FALLBACK
    try:
        burst = int(env_burst) if env_burst not in (None, "", "${MEMORY_API_RATE_LIMIT_BURST}") else int(
            limits.get("burst", RATE_LIMIT_BURST_FALLBACK)
        )
    except Exception:
        burst = RATE_LIMIT_BURST_FALLBACK
    enabled = bool(limits.get("rate_limit_enabled", False))
    if enabled_env:
        enabled = str(enabled_env).lower() in {"1", "true", "yes", "on"}
    return {
        "max_request_bytes": max(0, max_bytes),
        "requests_per_minute": max(0, per_min),
        "burst": max(0, burst),
        "rate_limit_enabled": enabled,
    }


def _require_auth(request: Request) -> None:
    s = _auth_settings()
    if not s.get("enabled"):
        return
    header = s.get("header") or "X-API-Token"
    expected = s.get("token") or ""
    if not expected:
        raise HTTPException(status_code=401, detail="auth enabled but no token configured")
    got = request.headers.get(header)
    token_map = s.get("token_map") or {}
    # Allow if token matches single-token config OR exists in token_map
    if got == expected:
        return
    if got and got in token_map:
        return
    raise HTTPException(status_code=401, detail="unauthorized")


def _resolve_tenant(request: Request) -> str:
    """Resolve tenant from auth config/token; fallback to header when auth disabled."""

    s = _auth_settings()
    header = s.get("header") or "X-API-Token"
    if s.get("enabled"):
        got = request.headers.get(header)
        token_map = s.get("token_map") or {}
        if got:
            if token_map and got in token_map:
                return token_map[got]
            # single-token mode: use configured tenant_id if token matches
            if got == (s.get("token") or ""):
                tenant = s.get("tenant_id") or ""
                if tenant:
                    return tenant
        raise HTTPException(status_code=401, detail="unauthorized or tenant_not_mapped")

    # auth disabled: accept explicit tenant header (development only)
    tenant = request.headers.get("X-Tenant-ID") or request.headers.get("x-tenant-id")
    if not tenant:
        raise HTTPException(status_code=400, detail="missing X-Tenant-ID header")
    return tenant


def _inject_tenant(body: Any, tenant_id: str) -> GraphUpsertRequest:
    """Force all nodes/edges to carry the caller tenant_id to prevent cross-tenant writes.

    Accepts dict or GraphUpsertRequest for flexibility; returns validated model.
    """

    try:
        data = body.model_dump() if hasattr(body, "model_dump") else dict(body)
    except Exception:
        raise HTTPException(status_code=422, detail="invalid_graph_payload")

    for seq_name in ("segments", "evidences", "entities", "events", "places", "time_slices", "edges"):
        items = data.get(seq_name) or []
        new_items = []
        for item in items:
            if not isinstance(item, dict):
                try:
                    item = dict(item)
                except Exception:
                    continue
            item["tenant_id"] = tenant_id
            new_items.append(item)
        data[seq_name] = new_items
    # Pending equivs
    peq_items = data.get("pending_equivs") or []
    new_peq = []
    for item in peq_items:
        if not isinstance(item, dict):
            try:
                item = dict(item)
            except Exception:
                continue
        item["tenant_id"] = tenant_id
        new_peq.append(item)
    data["pending_equivs"] = new_peq
    try:
        return GraphUpsertRequest.model_validate(data)
    except Exception as exc:
        raise HTTPException(status_code=422, detail=str(exc))


def _content_length(request: Request) -> int:
    try:
        return int(request.headers.get("content-length", "0"))
    except Exception:
        return 0


def _resolve_rate_limit_key(request: Request) -> str:
    """Best-effort tenant key for throttling without enforcing auth in middleware."""

    settings = _auth_settings()
    header = settings.get("header") or "X-API-Token"
    token_map = settings.get("token_map") or {}
    token = request.headers.get(header, "")
    if token and token in token_map:
        return token_map[token]
    if token and token == (settings.get("token") or "") and settings.get("tenant_id"):
        return settings["tenant_id"]
    tenant = request.headers.get("X-Tenant-ID") or request.headers.get("x-tenant-id")
    if tenant:
        return str(tenant)
    client_host = getattr(request.client, "host", "") or "anonymous"
    return f"anon:{client_host}"


API_LIMITS = _api_limits()
MAX_REQUEST_BYTES = API_LIMITS.get("max_request_bytes", MAX_REQUEST_BYTES_FALLBACK)
RATE_LIMITER: Optional[TenantRateLimiter] = None
if API_LIMITS.get("rate_limit_enabled"):
    RATE_LIMITER = TenantRateLimiter(
        API_LIMITS.get("requests_per_minute", RATE_LIMIT_PER_MINUTE_FALLBACK),
        API_LIMITS.get("burst", RATE_LIMIT_BURST_FALLBACK),
    )

_LIMIT_SKIP_PATHS = {"/health", "/metrics", "/metrics_prom"}
_MUTATION_PATHS = {
    "/write",
    "/update",
    "/delete",
    "/link",
    "/rollback",
    "/batch_delete",
    "/batch_link",
    "/graph/v0/upsert",
    "/graph/v0/admin/equiv/pending",
    "/graph/v0/admin/equiv/approve",
    "/graph/v0/admin/equiv/reject",
}


async def _ensure_request_size(request: Request) -> Optional[PlainTextResponse]:
    if MAX_REQUEST_BYTES <= 0:
        return None
    if request.method.upper() not in {"POST", "PUT", "PATCH"}:
        return None
    if request.url.path in _LIMIT_SKIP_PATHS:
        return None
    content_len = _content_length(request)
    if content_len > MAX_REQUEST_BYTES:
        return PlainTextResponse("request entity too large", status_code=413)
    if content_len == 0:
        body = await request.body()
        if len(body) > MAX_REQUEST_BYTES:
            return PlainTextResponse("request entity too large", status_code=413)
        request._body = body  # allow downstream reuse
    return None


async def _maybe_rate_limit(request: Request) -> Optional[PlainTextResponse]:
    if RATE_LIMITER is None:
        return None
    if request.url.path not in _MUTATION_PATHS:
        return None
    key = _resolve_rate_limit_key(request)
    if RATE_LIMITER.allow(key):
        return None
    return PlainTextResponse("rate limit exceeded", status_code=429)


def _graph_status_from_code(code: int) -> str:
    if 400 <= code < 500:
        return "client_error"
    if code >= 500:
        return "server_error"
    return "ok"


def _record_graph_metrics(endpoint: str, started_at: float, status: str = "ok") -> None:
    duration_ms = int((time.perf_counter() - started_at) * 1000)
    record_graph_request(endpoint, status)
    add_graph_latency(endpoint, duration_ms)


# Initialize service and runtime config
svc = create_service()
graph_svc = GraphService(svc.graph)
equiv_store = EquivStore(graph_svc.store)
rtconf.load_overrides()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Lifespan context manager for FastAPI app.

    Startup: Best-effort initialization for development ergonomics.
    - Ensure Qdrant collections exist if vectors backend supports it.
    - Never fail startup if this step errors; keep service responsive.
    """
    try:
        if hasattr(svc, "vectors") and hasattr(svc.vectors, "ensure_collections"):
            await svc.vectors.ensure_collections()  # type: ignore[attr-defined]
    except Exception:
        # Do not block service on init failure
        pass
    yield
    # Shutdown: cleanup if needed (currently none)


app = FastAPI(title="MOYAN Memory Service", lifespan=lifespan)


@app.middleware("http")
async def enforce_api_limits(request: Request, call_next):
    size_resp = await _ensure_request_size(request)
    if size_resp is not None:
        return size_resp
    rate_resp = await _maybe_rate_limit(request)
    if rate_resp is not None:
        return rate_resp
    return await call_next(request)


class SearchBody(BaseModel):
    query: str
    topk: int = 10
    expand_graph: bool = True
    threshold: Optional[float] = None
    filters: Optional[Dict[str, Any]] = None


class TimelineSummaryBody(BaseModel):
    query: Optional[str] = None
    filters: Optional[Dict[str, Any]] = None
    start_time: Optional[float] = None
    end_time: Optional[float] = None
    max_segments: int = 100
    granularity: str = "clip"
    include_semantic: bool = True
    graph_params: Optional[Dict[str, Any]] = None
    topk_per_segment: int = 3
    topk_search: int = 200


class ObjectSearchBody(BaseModel):
    objects: List[str]
    scene: Optional[str] = None
    query: Optional[str] = None
    filters: Optional[Dict[str, Any]] = None
    modalities: Optional[List[str]] = None
    graph_params: Optional[Dict[str, Any]] = None
    topk: int = 20


class SpeechSearchBody(BaseModel):
    keywords: List[str]
    speaker: Optional[str] = None
    filters: Optional[Dict[str, Any]] = None
    time_range: Optional[Dict[str, float]] = None
    topk: int = 20


class EntityAnchorBody(BaseModel):
    entity: str
    action: Optional[str] = None
    time_hint: Optional[str] = None
    filters: Optional[Dict[str, Any]] = None
    graph_params: Optional[Dict[str, Any]] = None
    topk: int = 20


class WriteBody(BaseModel):
    entries: List[Dict[str, Any]]
    links: Optional[List[Dict[str, Any]]] = None
    upsert: bool = True


class UpdateBody(BaseModel):
    id: str
    patch: Dict[str, Any]
    reason: Optional[str] = None
    confirm: Optional[bool] = None


class DeleteBody(BaseModel):
    id: str
    soft: bool = True
    reason: Optional[str] = None
    confirm: Optional[bool] = None


class LinkBody(BaseModel):
    src_id: str
    dst_id: str
    rel_type: str
    weight: Optional[float] = None
    confirm: Optional[bool] = None


class RollbackBody(BaseModel):
    version: str


@app.get("/health")
async def health():
    return await svc.health_check()


@app.get("/metrics")
async def metrics():
    return get_metrics()


@app.get("/metrics_prom")
async def metrics_prom():
    text = as_prometheus_text()
    return PlainTextResponse(text)


@app.post("/search")
async def search(body: SearchBody):
    filters = SearchFilters.model_validate(body.filters) if body.filters else None
    res = await svc.search(
        body.query,
        topk=body.topk,
        filters=filters,
        expand_graph=body.expand_graph,
        threshold=body.threshold,
    )
    # Pydantic models are JSON-serializable as dicts
    return res.model_dump()


@app.post("/timeline_summary")
async def timeline_summary(body: TimelineSummaryBody):
    filters = SearchFilters.model_validate(body.filters) if body.filters else None
    res = await svc.timeline_summary(
        query=body.query,
        filters=filters,
        start_time=body.start_time,
        end_time=body.end_time,
        max_segments=body.max_segments,
        granularity=body.granularity,
        include_semantic=body.include_semantic,
        graph_params=body.graph_params,
        topk_per_segment=body.topk_per_segment,
        topk_search=body.topk_search,
    )
    return res


@app.post("/speech_search")
async def speech_search(body: SpeechSearchBody):
    filters = SearchFilters.model_validate(body.filters) if body.filters else None
    res = await svc.speech_search(
        keywords=body.keywords,
        speaker=body.speaker,
        filters=filters,
        time_range=body.time_range,
        topk=body.topk,
    )
    return res


@app.post("/entity_event_anchor")
async def entity_event_anchor(body: EntityAnchorBody):
    filters = SearchFilters.model_validate(body.filters) if body.filters else None
    res = await svc.entity_event_anchor(
        entity=body.entity,
        action=body.action,
        time_hint=body.time_hint,
        filters=filters,
        graph_params=body.graph_params,
        topk=body.topk,
    )
    return res


@app.post("/object_search")
async def object_search(body: ObjectSearchBody):
    filters = SearchFilters.model_validate(body.filters) if body.filters else None
    res = await svc.object_search(
        objects=body.objects,
        scene=body.scene,
        query=body.query,
        filters=filters,
        modalities=body.modalities,
        graph_params=body.graph_params,
        topk=body.topk,
    )
    return res


@app.post("/write")
async def write(body: WriteBody, request: Request):
    _require_auth(request)
    try:
        entries = [MemoryEntry.model_validate(e) for e in body.entries]
        links = [Edge.model_validate(l) for l in body.links] if body.links else None
        ver = await svc.write(entries, links, upsert=body.upsert)
        return ver.model_dump()
    except Exception as e:
        # Expose underlying error to client to simplify diagnostics during experiments
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/update")
async def update(body: UpdateBody, request: Request):
    _require_auth(request)
    try:
        ver = await svc.update(body.id, body.patch, reason=body.reason, confirm=body.confirm)
        return ver.model_dump()
    except SafetyError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.post("/delete")
async def delete(body: DeleteBody, request: Request):
    _require_auth(request)
    try:
        ver = await svc.delete(body.id, soft=body.soft, reason=body.reason, confirm=body.confirm)
        return ver.model_dump()
    except SafetyError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.post("/link")
async def link(body: LinkBody, request: Request):
    _require_auth(request)
    try:
        ok = await svc.link(body.src_id, body.dst_id, body.rel_type, weight=body.weight, confirm=body.confirm)
        return {"ok": ok}
    except SafetyError as e:
        raise HTTPException(status_code=409, detail=str(e))


@app.post("/rollback")
async def rollback(body: RollbackBody):
    ok = await svc.rollback_version(body.version)
    if not ok:
        raise HTTPException(status_code=400, detail=f"cannot rollback version {body.version}")
    return {"ok": True}


# ---- Batch editing (dangerous operations guarded) ----
class BatchDeleteBody(BaseModel):
    ids: List[str]
    soft: bool = True
    reason: Optional[str] = None
    confirm: Optional[bool] = None


@app.post("/batch_delete")
async def batch_delete(body: BatchDeleteBody, request: Request):
    _require_auth(request)
    if not body.ids:
        return {"ok": True, "deleted": 0, "errors": []}
    results = {"deleted": 0, "errors": []}
    for mid in body.ids:
        try:
            await svc.delete(mid, soft=body.soft, reason=body.reason, confirm=body.confirm)
            results["deleted"] += 1
        except SafetyError as e:
            results["errors"].append({"id": mid, "error": str(e)})
    if results["errors"]:
        # partial success → 409 to indicate conflicts
        raise HTTPException(status_code=409, detail=results)
    return {"ok": True, **results}


class BatchLinkBody(BaseModel):
    links: List[LinkBody]
    confirm: Optional[bool] = None


@app.post("/batch_link")
async def batch_link(body: BatchLinkBody):
    if not body.links:
        return {"ok": True, "linked": 0, "errors": []}
    results = {"linked": 0, "errors": []}
    for l in body.links:
        try:
            ok = await svc.link(l.src_id, l.dst_id, l.rel_type, weight=l.weight, confirm=(l.confirm if l.confirm is not None else body.confirm))
            if ok:
                results["linked"] += 1
        except SafetyError as e:
            results["errors"].append({"src": l.src_id, "dst": l.dst_id, "rel": l.rel_type, "error": str(e)})
    if results["errors"]:
        raise HTTPException(status_code=409, detail=results)
    return {"ok": True, **results}


# ---- Equivalence pending workflow endpoints ----
class EqPair(BaseModel):
    src_id: str
    dst_id: str
    score: Optional[float] = None
    reason: Optional[str] = None


class EqPairsBody(BaseModel):
    pairs: List[EqPair]
    weight: Optional[float] = None  # for confirm
    limit: Optional[int] = None     # for list


@app.get("/equiv/pending")
async def equiv_pending_list(limit: Optional[int] = 50):
    lim = int(limit or 50)
    return await svc.list_pending_equivalence(limit=lim)


@app.post("/equiv/pending/add")
async def equiv_pending_add(body: EqPairsBody, request: Request):
    _require_auth(request)
    pairs = [(p.src_id, p.dst_id) for p in (body.pairs or [])]
    scores = [p.score for p in (body.pairs or [])]
    reasons = [p.reason for p in (body.pairs or [])]
    n = await svc.add_pending_equivalence(pairs, scores=scores, reasons=reasons)
    return {"ok": True, "added": int(n)}


@app.post("/equiv/pending/confirm")
async def equiv_pending_confirm(body: EqPairsBody, request: Request):
    _require_auth(request)
    pairs = [(p.src_id, p.dst_id) for p in (body.pairs or [])]
    n = await svc.confirm_pending_equivalence(pairs, weight=body.weight)
    return {"ok": True, "confirmed": int(n)}


@app.post("/equiv/pending/remove")
async def equiv_pending_remove(body: EqPairsBody, request: Request):
    _require_auth(request)
    pairs = [(p.src_id, p.dst_id) for p in (body.pairs or [])]
    n = await svc.remove_pending_equivalence(pairs)
    return {"ok": True, "removed": int(n)}


# ---- Runtime hot-config endpoints ----

class RerankWeightsBody(BaseModel):
    alpha_vector: Optional[float] = None
    beta_bm25: Optional[float] = None
    gamma_graph: Optional[float] = None
    delta_recency: Optional[float] = None
    user_boost: Optional[float] = None
    domain_boost: Optional[float] = None
    session_boost: Optional[float] = None


@app.get("/config/search/rerank")
async def get_rerank_weights():
    return rtconf.get_rerank_weights_override()


@app.post("/config/search/rerank")
async def set_rerank_weights(body: RerankWeightsBody):
    data = {k: v for k, v in body.model_dump(exclude_none=True).items()}
    rtconf.set_rerank_weights(data)
    rtconf.save_overrides()
    return {"ok": True, "override": rtconf.get_rerank_weights_override()}


class GraphParamsBody(BaseModel):
    rel_whitelist: Optional[List[str]] = None
    max_hops: Optional[int] = None
    neighbor_cap_per_seed: Optional[int] = None
    restrict_to_user: Optional[bool] = None
    restrict_to_domain: Optional[bool] = None
    allow_cross_user: Optional[bool] = None
    allow_cross_domain: Optional[bool] = None


@app.get("/config/graph")
async def get_graph_params():
    return rtconf.get_graph_params_override()


@app.post("/config/graph")
async def set_graph_params(body: GraphParamsBody):
    rtconf.set_graph_params(
        rel_whitelist=body.rel_whitelist,
        max_hops=body.max_hops,
        neighbor_cap_per_seed=body.neighbor_cap_per_seed,
        restrict_to_user=body.restrict_to_user,
        restrict_to_domain=body.restrict_to_domain,
        allow_cross_user=body.allow_cross_user,
        allow_cross_domain=body.allow_cross_domain,
    )
    rtconf.save_overrides()
    return {"ok": True, "override": rtconf.get_graph_params_override()}


# ---- Scoping hot-config endpoints ----
class ScopingParamsBody(BaseModel):
    default_scope: Optional[str] = None  # session|domain|user
    user_match_mode: Optional[str] = None  # any|all
    fallback_order: Optional[List[str]] = None  # e.g., ["session","domain","user"]
    require_user: Optional[bool] = None


@app.get("/config/search/scoping")
async def get_scoping_params():
    return rtconf.get_scoping_override()


@app.post("/config/search/scoping")
async def set_scoping_params(body: ScopingParamsBody):
    rtconf.set_scoping_params(
        default_scope=body.default_scope,
        user_match_mode=body.user_match_mode,
        fallback_order=body.fallback_order,
        require_user=body.require_user,
    )
    rtconf.save_overrides()
    return {"ok": True, "override": rtconf.get_scoping_override()}


# ---- ANN default modalities hot-config ----
class AnnParamsBody(BaseModel):
    default_modalities: Optional[List[str]] = None  # e.g., ["text","image","audio"]
    default_all_modalities: Optional[bool] = None   # if true and list omitted, use all


@app.get("/config/search/ann")
async def get_ann_params():
    return rtconf.get_ann_override()


@app.post("/config/search/ann")
async def set_ann_params(body: AnnParamsBody):
    rtconf.set_ann_params(default_modalities=body.default_modalities, default_all_modalities=body.default_all_modalities)
    rtconf.save_overrides()
    return {"ok": True, "override": rtconf.get_ann_override()}


# ---- Graph v0.1 endpoints ----
class GraphUpsertBody(GraphUpsertRequest):
    """Graph upsert body without requiring tenant_id from client."""

    model_config = ConfigDict(extra="allow")



@app.post("/graph/v0/upsert")
async def graph_upsert(body: GraphUpsertBody, request: Request):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    try:
        req_model = _inject_tenant(body, tenant_id)
        await graph_svc.upsert(req_model)
        return {"ok": True}
    except GraphValidationError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except Exception as e:  # pragma: no cover - runtime safety net
        raise HTTPException(status_code=500, detail=str(e))


class PendingEquivBody(BaseModel):
    pending_equivs: List[PendingEquiv]


@app.post("/graph/v0/admin/equiv/pending")
async def graph_equiv_pending(body: PendingEquivBody, request: Request):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    try:
        items = [pe.model_copy(update={"tenant_id": tenant_id}) for pe in body.pending_equivs]
        equiv_store.upsert_pending(tenant_id=tenant_id, records=items)
        return {"ok": True, "count": len(items)}
    except Exception as exc:  # pragma: no cover
        raise HTTPException(status_code=500, detail=str(exc))


@app.get("/graph/v0/admin/equiv/pending")
async def graph_equiv_list(request: Request, status: str = "pending", limit: int = 200):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    items = equiv_store.list_pending(tenant_id=tenant_id, status=status, limit=limit)
    return {"items": items}


class ApproveEquivBody(BaseModel):
    pending_id: str
    reviewer: Optional[str] = None


@app.post("/graph/v0/admin/equiv/approve")
async def graph_equiv_approve(body: ApproveEquivBody, request: Request):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    res = equiv_store.approve(tenant_id=tenant_id, pending_id=body.pending_id, reviewer=body.reviewer)
    if res.get("merged", 0) == 0:
        raise HTTPException(status_code=404, detail="pending_equiv_not_found")
    return {"ok": True, "merged": res.get("merged", 0)}


class RejectEquivBody(BaseModel):
    pending_id: str
    reviewer: Optional[str] = None


@app.post("/graph/v0/admin/equiv/reject")
async def graph_equiv_reject(body: RejectEquivBody, request: Request):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    res = equiv_store.reject(tenant_id=tenant_id, pending_id=body.pending_id, reviewer=body.reviewer)
    if res.get("updated", 0) == 0:
        raise HTTPException(status_code=404, detail="pending_equiv_not_found")
    return {"ok": True, "updated": res.get("updated", 0)}


class CleanupTTLBody(BaseModel):
    buffer_hours: float = 24.0
    limit: int = 500
    dry_run: bool = False


@app.post("/graph/v0/admin/ttl/cleanup")
async def graph_ttl_cleanup(body: CleanupTTLBody, request: Request):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    started = time.perf_counter()
    try:
        res = await graph_svc.store.cleanup_expired(
            tenant_id=tenant_id,
            buffer_hours=body.buffer_hours,
            limit=body.limit,
            dry_run=body.dry_run,
        )
        # TTL cleanup metrics (treat dry_run as a separate status)
        status = "dry_run" if body.dry_run else "ok"
        record_ttl_cleanup(status, res.get("nodes", 0), res.get("edges", 0))
        add_graph_latency("ttl.cleanup", int((time.perf_counter() - started) * 1000))
        return {"ok": True, "deleted": res}
    except Exception:
        record_ttl_cleanup("error", 0, 0)
        add_graph_latency("ttl.cleanup", int((time.perf_counter() - started) * 1000))
        raise


@app.get("/graph/v0/admin/export_srot")
async def graph_export_srot(
    request: Request,
    rel: Optional[str] = None,
    min_confidence: Optional[float] = None,
    limit: int = 1000,
    cursor: Optional[str] = None,
):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    rels = [r.strip() for r in rel.split(",")] if rel else None
    page = await graph_svc.store.export_srot(
        tenant_id=tenant_id,
        rel_types=rels,
        min_confidence=min_confidence,
        limit=limit,
        cursor=cursor,
    )
    return page


@app.get("/graph/v0/segments")
async def graph_list_segments(
    request: Request,
    source_id: Optional[str] = None,
    start: Optional[float] = None,
    end: Optional[float] = None,
    modality: Optional[str] = None,
    limit: int = 200,
):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    started = time.perf_counter()
    try:
        res = await graph_svc.list_segments(
            tenant_id=tenant_id,
            source_id=source_id,
            start=start,
            end=end,
            modality=modality,
            limit=limit,
        )
        _record_graph_metrics("segments.list", started)
        return {"items": res}
    except HTTPException as exc:
        _record_graph_metrics("segments.list", started, _graph_status_from_code(exc.status_code))
        raise
    except Exception:
        _record_graph_metrics("segments.list", started, "server_error")
        raise


@app.get("/graph/v0/entities/{entity_id}/timeline")
async def graph_entity_timeline(request: Request, entity_id: str, limit: int = 200):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    bounded_limit = max(1, min(limit, 500))
    started = time.perf_counter()
    try:
        res = await graph_svc.entity_timeline(
            tenant_id=tenant_id,
            entity_id=entity_id,
            limit=bounded_limit,
        )
        logger.info(
            "graph.entity.timeline",
            extra={
                "event": "graph.entity.timeline",
                "tenant_id": tenant_id,
                "entity_id": entity_id,
                "limit": bounded_limit,
                "count": len(res),
                "status": "ok",
            },
        )
        _record_graph_metrics("entity.timeline", started)
        return {"items": res}
    except HTTPException as exc:
        _record_graph_metrics("entity.timeline", started, _graph_status_from_code(exc.status_code))
        raise
    except Exception:
        _record_graph_metrics("entity.timeline", started, "server_error")
        raise


@app.get("/graph/v0/events")
async def graph_list_events(
    request: Request,
    segment_id: Optional[str] = None,
    entity_id: Optional[str] = None,
    place_id: Optional[str] = None,
    source_id: Optional[str] = None,
    relation: Optional[str] = None,  # NEXT_EVENT|CAUSES|CO_OCCURS_WITH
    layer: Optional[str] = None,  # fact|semantic|hypothesis
    status: Optional[str] = None,  # candidate|accepted|rejected
    limit: int = 100,
):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    bounded_limit = max(1, min(limit, 500))
    started = time.perf_counter()
    try:
        res = await graph_svc.list_events(
            tenant_id=tenant_id,
            segment_id=segment_id,
            entity_id=entity_id,
            place_id=place_id,
            source_id=source_id,
            relation=relation,
            layer=layer,
            status=status,
            limit=bounded_limit,
        )
        logger.info(
            "graph.events.list",
            extra={
                "event": "graph.events.list",
                "tenant_id": tenant_id,
                "segment_id": segment_id,
                "entity_id": entity_id,
                "place_id": place_id,
                "source_id": source_id,
                "limit": bounded_limit,
                "count": len(res),
                "status": "ok",
            },
        )
        _record_graph_metrics("events.list", started)
        return {"items": res}
    except HTTPException as exc:
        _record_graph_metrics("events.list", started, _graph_status_from_code(exc.status_code))
        raise
    except Exception:
        _record_graph_metrics("events.list", started, "server_error")
        raise


@app.get("/graph/v0/places")
async def graph_list_places(
    request: Request,
    name: Optional[str] = None,
    segment_id: Optional[str] = None,
    covers_timeslice: Optional[str] = None,
    limit: int = 100,
):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    bounded_limit = max(1, min(limit, 500))
    started = time.perf_counter()
    try:
        res = await graph_svc.list_places(
            tenant_id=tenant_id,
            name=name,
            segment_id=segment_id,
            covers_timeslice=covers_timeslice,
            limit=bounded_limit,
        )
        logger.info(
            "graph.places.list",
            extra={
                "event": "graph.places.list",
                "tenant_id": tenant_id,
                "place_name": name,
                "segment_id": segment_id,
                "limit": bounded_limit,
                "count": len(res),
                "status": "ok",
            },
        )
        _record_graph_metrics("places.list", started)
        return {"items": res}
    except HTTPException as exc:
        _record_graph_metrics("places.list", started, _graph_status_from_code(exc.status_code))
        raise
    except Exception:
        _record_graph_metrics("places.list", started, "server_error")
        raise


@app.get("/graph/v0/events/{event_id}")
async def graph_get_event(request: Request, event_id: str):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    started = time.perf_counter()
    try:
        data = await graph_svc.event_detail(tenant_id=tenant_id, event_id=event_id)
        if not data:
            _record_graph_metrics("events.detail", started, "not_found")
            raise HTTPException(status_code=404, detail="event_not_found")
        _record_graph_metrics("events.detail", started)
        return {"item": data}
    except HTTPException as exc:
        if exc.status_code != 404:
            _record_graph_metrics("events.detail", started, _graph_status_from_code(exc.status_code))
        raise
    except Exception:
        _record_graph_metrics("events.detail", started, "server_error")
        raise


@app.get("/graph/v0/explain/first_meeting")
async def graph_explain_first_meeting(request: Request, me_id: str, other_id: str):
    """Explain the first meeting between two entities within the current tenant."""
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    started = time.perf_counter()
    try:
        data = await graph_svc.explain_first_meeting(
            tenant_id=tenant_id,
            me_id=me_id,
            other_id=other_id,
        )
        _record_graph_metrics("explain.first_meeting", started)
        return {"item": data}
    except Exception:
        _record_graph_metrics("explain.first_meeting", started, "server_error")
        raise


@app.get("/graph/v0/explain/event/{event_id}")
async def graph_explain_event(request: Request, event_id: str):
    """Return a structured evidence chain for a given event."""
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    started = time.perf_counter()
    try:
        data = await graph_svc.explain_event_evidence(tenant_id=tenant_id, event_id=event_id)
        if not data.get("event"):
            _record_graph_metrics("explain.event", started, "not_found")
            raise HTTPException(status_code=404, detail="event_not_found")
        _record_graph_metrics("explain.event", started)
        return {"item": data}
    except HTTPException as exc:
        if exc.status_code != 404:
            _record_graph_metrics("explain.event", started, _graph_status_from_code(exc.status_code))
        raise
    except Exception:
        _record_graph_metrics("explain.event", started, "server_error")
        raise


@app.get("/graph/v0/places/{place_id}")
async def graph_get_place(request: Request, place_id: str):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    started = time.perf_counter()
    try:
        data = await graph_svc.place_detail(tenant_id=tenant_id, place_id=place_id)
        if not data:
            _record_graph_metrics("places.detail", started, "not_found")
            raise HTTPException(status_code=404, detail="place_not_found")
        _record_graph_metrics("places.detail", started)
        return {"item": data}
    except HTTPException as exc:
        if exc.status_code != 404:
            _record_graph_metrics("places.detail", started, _graph_status_from_code(exc.status_code))
        raise
    except Exception:
        _record_graph_metrics("places.detail", started, "server_error")
        raise


# ---- Graph admin helpers ----
class BuildEventRelationsBody(BaseModel):
    source_id: Optional[str] = None
    place_id: Optional[str] = None
    limit: int = 1000
    create_causes: bool = True


@app.post("/graph/v0/admin/build_event_relations")
async def graph_build_event_relations(body: BuildEventRelationsBody, request: Request):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    started = time.perf_counter()
    try:
        res = await graph_svc.build_event_relations(
            tenant_id=tenant_id,
            source_id=body.source_id,
            place_id=body.place_id,
            limit=body.limit,
            create_causes=body.create_causes,
        )
        _record_graph_metrics("admin.event_relations", started)
        return {"result": res}
    except Exception:
        _record_graph_metrics("admin.event_relations", started, "server_error")
        raise


class BuildTimeSlicesBody(BaseModel):
    window_seconds: float = 3600.0
    source_id: Optional[str] = None
    modality: Optional[str] = None
    modes: Optional[List[str]] = None  # e.g., ["media_window","day","hour"]


@app.post("/graph/v0/admin/build_timeslices")
async def graph_build_timeslices(body: BuildTimeSlicesBody, request: Request):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    started = time.perf_counter()
    try:
        res = await graph_svc.build_time_slices_from_segments(
            tenant_id=tenant_id,
            window_seconds=body.window_seconds,
            source_id=body.source_id,
            modality=body.modality,
            modes=body.modes,
        )
        _record_graph_metrics("admin.timeslices", started)
        return {"result": res}
    except Exception:
        _record_graph_metrics("admin.timeslices", started, "server_error")
        raise


class BuildCooccursBody(BaseModel):
    min_weight: float = 1.0


@app.post("/graph/v0/admin/build_cooccurs")
async def graph_build_cooccurs(body: BuildCooccursBody, request: Request):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    started = time.perf_counter()
    try:
        res = await graph_svc.build_cooccurs_from_timeslices(
            tenant_id=tenant_id,
            min_weight=body.min_weight,
        )
        _record_graph_metrics("admin.cooccurs", started)
        return {"result": res}
    except Exception:
        _record_graph_metrics("admin.cooccurs", started, "server_error")
        raise


@app.get("/graph/v0/timeslices")
async def graph_list_timeslices(
    request: Request,
    kind: Optional[str] = None,
    covers_segment: Optional[str] = None,
    covers_event: Optional[str] = None,
    limit: int = 200,
):
    _require_auth(request)
    tenant_id = _resolve_tenant(request)
    bounded_limit = max(1, min(limit, 500))
    started = time.perf_counter()
    try:
        res = await graph_svc.list_time_slices(
            tenant_id=tenant_id,
            kind=kind,
            covers_segment=covers_segment,
            covers_event=covers_event,
            limit=bounded_limit,
        )
        _record_graph_metrics("timeslices.list", started)
        return {"items": res}
    except HTTPException as exc:
        _record_graph_metrics("timeslices.list", started, _graph_status_from_code(exc.status_code))
        raise
    except Exception:
        _record_graph_metrics("timeslices.list", started, "server_error")
        raise


# ---- Qdrant modality weights hot-config ----
class ModalityWeightsBody(BaseModel):
    weights: Optional[Dict[str, float]] = None


@app.get("/config/search/modality_weights")
async def get_modality_weights():
    try:
        if hasattr(svc, "vectors") and hasattr(svc.vectors, "_mod_weights"):
            return {"weights": getattr(svc.vectors, "_mod_weights", {})}
    except Exception:
        pass
    return {"weights": {}}


@app.post("/config/search/modality_weights")
async def set_modality_weights(body: ModalityWeightsBody):
    try:
        if hasattr(svc, "vectors"):
            setter = getattr(svc.vectors, "set_modality_weights", None)
            if callable(setter):
                setter(body.weights)
                return {"ok": True, "weights": getattr(svc.vectors, "_mod_weights", {})}
    except Exception:
        pass
    return {"ok": False}


@app.post("/admin/ensure_collections")
async def admin_ensure_collections():
    try:
        await svc.vectors.ensure_collections()  # type: ignore[attr-defined]
        return {"ok": True}
    except Exception as e:
        return {"ok": False, "error": str(e)}


@app.post("/admin/run_ttl")
async def admin_run_ttl():
    changed = await svc.run_ttl_cleanup_now()
    return {"ok": True, "changed": int(changed)}


class DecayBody(BaseModel):
    factor: float = 0.9
    rel_whitelist: Optional[List[str]] = None
    min_weight: float = 0.0


@app.post("/admin/decay_edges")
async def admin_decay_edges(body: DecayBody):
    ok = await svc.decay_graph_edges(factor=body.factor, rel_whitelist=body.rel_whitelist, min_weight=body.min_weight)
    return {"ok": bool(ok)}
