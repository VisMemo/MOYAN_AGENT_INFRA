from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import Any, Dict, List, Optional, Tuple
from fastapi import FastAPI, HTTPException, Request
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
from fastapi.responses import PlainTextResponse
from pydantic import BaseModel
from modules.memory.application.service import MemoryService, SafetyError
from modules.memory.application.config import load_memory_config
from modules.memory.application.metrics import get_metrics, as_prometheus_text
from modules.memory.application import runtime_config as rtconf
from modules.memory.contracts.memory_models import MemoryEntry, Edge, SearchFilters
from modules.memory.infra.qdrant_store import QdrantStore
from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.infra.audit_store import AuditStore
from urllib.parse import urlparse, urlunparse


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
    # env overrides
    try:
        env_enabled = str(os.getenv("MEMORY_API_AUTH_ENABLED", "")).lower()
        if env_enabled in ("true", "1", "yes"):
            auth["enabled"] = True
    except Exception:
        pass
    if os.getenv("MEMORY_API_TOKEN"):
        auth["token"] = os.getenv("MEMORY_API_TOKEN")
    return {
        "enabled": bool(auth.get("enabled", False)),
        "header": str(auth.get("header", "X-API-Token")),
        "token": str(auth.get("token", "")),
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
    if not got or got != expected:
        raise HTTPException(status_code=401, detail="unauthorized")


# Initialize service and runtime config
svc = create_service()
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
