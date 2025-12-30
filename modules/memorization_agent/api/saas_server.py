from __future__ import annotations

import asyncio
import json
import os
from dataclasses import asdict
from datetime import datetime, timedelta, timezone, date
from typing import Any, Callable, Dict, List, Optional

from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field

from modules.memorization_agent.adapters.blob_store import BlobStore, LocalBlobStore, StoredBlob
from modules.memorization_agent.adapters.job_store import InMemoryJobStore, JobStore
from modules.memorization_agent.adapters.sqlite_api_key_store import SqliteApiKeyStore
from modules.memorization_agent.adapters.sqlite_identity_registry import SqliteIdentityRegistry
from modules.memorization_agent.adapters.sqlite_job_store import SqliteJobStore
from modules.memorization_agent.adapters.sqlite_person_registry import SqlitePersonRegistry
from modules.memorization_agent.adapters.usage_event_store import (
    InMemoryUsageEventStore,
    SqliteUsageEventStore,
    UsageEventStore,
)
from modules.memorization_agent.application.config import build_routing_context, load_memorization_config
from modules.memorization_agent.application.memory_config import resolve_memory_api_url
from modules.memorization_agent.application.pipeline_runner import PipelineRunner, build_pipeline_runner
from modules.memorization_agent.application.usage_aggregator import UsageAggregator, UsageAggregatorConfig
from modules.memorization_agent.application.services.routing import build_routing_headers
from modules.memorization_agent.api.graph_client import GraphApiClient


class TenantAuth(Callable[[Request], str]):
    """Very small auth shim.

    Env format:
      - MEMA_API_KEYS_JSON='{"api_key_1":"tenant_a","api_key_2":"tenant_b"}'
    """

    def __init__(self, key_to_tenant: Dict[str, str]) -> None:
        self._key_to_tenant = dict(key_to_tenant)

    @classmethod
    def from_env(cls) -> "TenantAuth":
        raw = os.getenv("MEMA_API_KEYS_JSON", "").strip()
        if not raw:
            return cls({})
        try:
            data = json.loads(raw)
        except Exception as e:  # pragma: no cover
            raise RuntimeError(f"invalid_MEMA_API_KEYS_JSON: {e}") from e
        if not isinstance(data, dict):
            raise RuntimeError("invalid_MEMA_API_KEYS_JSON: expected object")
        mapping: Dict[str, str] = {}
        for k, v in data.items():
            if isinstance(k, str) and isinstance(v, str) and k and v:
                mapping[k] = v
        return cls(mapping)

    def __call__(self, req: Request) -> str:
        api_key = req.headers.get("x-api-key") or ""
        tenant_id = self._key_to_tenant.get(api_key)
        if not tenant_id:
            raise HTTPException(status_code=401, detail="unauthorized")
        return tenant_id


class SqliteTenantAuth:
    def __init__(self, store: SqliteApiKeyStore) -> None:
        self._store = store

    def __call__(self, req: Request) -> str:
        api_key = req.headers.get("x-api-key") or ""
        tenant_id = self._store.resolve_tenant(api_key=api_key)
        if not tenant_id:
            raise HTTPException(status_code=401, detail="unauthorized")
        return tenant_id


def _admin_guard(req: Request) -> None:
    want = os.getenv("MEMA_ADMIN_KEY", "").strip()
    got = (req.headers.get("x-admin-key") or "").strip()
    if not want or got != want:
        raise HTTPException(status_code=403, detail="forbidden")


def _internal_guard(req: Request) -> None:
    want = os.getenv("MEMA_INTERNAL_KEY", "").strip()
    if not want:
        return
    got = (req.headers.get("x-internal-key") or "").strip()
    if got != want:
        raise HTTPException(status_code=403, detail="forbidden")


def _parse_date_str(raw: Optional[str]) -> Optional[date]:
    if raw is None:
        return None
    txt = str(raw).strip()
    if not txt:
        return None
    try:
        return datetime.fromisoformat(txt).date()
    except Exception:
        return None


class IngestJobRequest(BaseModel):
    video_path: Optional[str] = Field(None, description="Server-local path (legacy; prefer upload_id).")
    upload_id: Optional[str] = Field(None, description="Upload id returned by /v1/uploads/video.")
    user_ids: Optional[List[str]] = None
    memory_domain: Optional[str] = None


class UsageEventsBody(BaseModel):
    events: List[Dict[str, Any]]
    run_id: Optional[str] = None
    trace_id: Optional[str] = None


class UsageDailyAggregateBody(BaseModel):
    days: Optional[int] = 1
    start_date: Optional[str] = None
    end_date: Optional[str] = None


class IngestJobResponse(BaseModel):
    job_id: str
    status: str


class JobStatusResponse(BaseModel):
    job_id: str
    status: str
    tenant_id: str
    created_at: float
    updated_at: float
    result: Optional[Dict[str, Any]] = None
    error: Optional[str] = None




def _build_routing_ctx(
    cfg: Dict[str, Any],
    *,
    tenant_id: str,
    video_path: str,
    run_id: Optional[str],
    trace_id: Optional[str],
    user_ids: Optional[List[str]],
    memory_domain: Optional[str],
) -> Dict[str, Any]:
    rctx = build_routing_context(cfg, video_path, run_id=run_id, trace_id=trace_id, tenant_id=tenant_id)
    data = rctx.as_dict()
    if user_ids is not None:
        data["user_id"] = list(user_ids)
    if memory_domain:
        data["memory_domain"] = memory_domain
    data["routing_headers"] = build_routing_headers(
        {"tenant_id": data.get("tenant_id"), "run_id": data.get("run_id"), "user_id": data.get("user_id")}
    )
    return data


def create_app(
    *,
    auth: Optional[Callable[[Request], str]] = None,
    job_store: Optional[JobStore] = None,
    blob_store: Optional[BlobStore] = None,
    person_registry: Optional[SqlitePersonRegistry] = None,
    identity_registry: Optional[SqliteIdentityRegistry] = None,
    usage_store: Optional[UsageEventStore] = None,
    pipeline_runner: Optional[PipelineRunner] = None,
    cfg: Optional[Dict[str, Any]] = None,
) -> FastAPI:
    db_path = os.getenv("MEMA_SAAS_DB", "").strip()
    if auth is None:
        if db_path:
            auth = SqliteTenantAuth(SqliteApiKeyStore(db_path))
        else:
            auth = TenantAuth.from_env()

    job_store = job_store or (SqliteJobStore(db_path) if db_path else InMemoryJobStore())
    blob_store = blob_store or LocalBlobStore(os.getenv("MEMA_UPLOAD_DIR", ".cache/memorization/uploads"))
    person_registry = person_registry or (SqlitePersonRegistry(db_path) if db_path else None)
    identity_registry = identity_registry or (SqliteIdentityRegistry(db_path) if db_path else None)
    usage_store = usage_store or (SqliteUsageEventStore(db_path) if db_path else InMemoryUsageEventStore())

    use_default_pipeline = pipeline_runner is None
    if cfg is None:
        cfg = load_memorization_config(os.getenv("MEMA_CONFIG"))
    memory_api_url = resolve_memory_api_url(cfg)

    if use_default_pipeline:
        def _extra_ctx_provider(routing_ctx: Dict[str, Any]) -> Dict[str, Any]:
            extra: Dict[str, Any] = {"graph_write_required": True}
            if memory_api_url:
                tenant = str(routing_ctx.get("tenant_id") or "default")
                extra["memory_client"] = GraphApiClient(memory_api_url, tenant)
                extra["memory_api_url"] = memory_api_url
            return extra

        pipeline_runner = build_pipeline_runner(cfg, extra_ctx_provider=_extra_ctx_provider)

    app = FastAPI(title="Memorization Agent SaaS API", version="v0")
    usage_agg_cfg = UsageAggregatorConfig.from_env()
    usage_agg: Optional[UsageAggregator] = None
    usage_agg_stop: Optional[asyncio.Event] = None
    usage_agg_task: Optional[asyncio.Task] = None
    if usage_agg_cfg.enabled:
        usage_agg = UsageAggregator(usage_store, usage_agg_cfg)

    def _tenant_id(request: Request) -> str:
        # Wrap callable auth objects to avoid FastAPI dependency edge-cases with callable instances.
        return auth(request)  # type: ignore[misc]

    @app.get("/health")
    async def health() -> Dict[str, Any]:
        return {"status": "ok", "service": "memorization_agent", "api": "saas", "version": "v0"}

    @app.on_event("startup")
    async def _start_usage_aggregator() -> None:
        nonlocal usage_agg_task, usage_agg_stop
        if usage_agg is None:
            return
        usage_agg_stop = asyncio.Event()
        usage_agg_task = asyncio.create_task(usage_agg.run_loop(usage_agg_stop))

    @app.on_event("shutdown")
    async def _stop_usage_aggregator() -> None:
        nonlocal usage_agg_task, usage_agg_stop
        if usage_agg_stop is not None:
            usage_agg_stop.set()
        if usage_agg_task is not None:
            try:
                await usage_agg_task
            except Exception:
                pass

    @app.post("/internal/usage/events")
    async def ingest_usage_events(body: UsageEventsBody, request: Request) -> Dict[str, Any]:
        _internal_guard(request)
        accepted, deduped = usage_store.append_events(body.events)
        return {"accepted": accepted, "deduped": deduped}

    @app.post("/internal/usage/aggregate/daily")
    async def aggregate_usage_daily(body: UsageDailyAggregateBody, request: Request) -> Dict[str, Any]:
        _internal_guard(request)
        start_date = _parse_date_str(body.start_date)
        end_date = _parse_date_str(body.end_date)
        days = int(body.days) if body.days is not None else None
        if days is not None and days > 0:
            today = datetime.now(timezone.utc).date()
            end_date = end_date or today
            start_date = start_date or (end_date - timedelta(days=days - 1))
        records = usage_store.aggregate_daily(start_date=start_date, end_date=end_date)
        return {
            "count": len(records),
            "start_date": (start_date.isoformat() if start_date else None),
            "end_date": (end_date.isoformat() if end_date else None),
            "records": [asdict(r) for r in records],
        }

    def _memory_client(tenant_id: str) -> GraphApiClient:
        if not memory_api_url:
            raise HTTPException(status_code=400, detail="MEMA_MEMORY_API_URL_required")
        return GraphApiClient(memory_api_url, tenant_id)

    @app.post("/v1/admin/api_keys")
    async def admin_create_api_key(body: Dict[str, Any], request: Request) -> Dict[str, Any]:
        _admin_guard(request)
        if not db_path:
            raise HTTPException(status_code=400, detail="MEMA_SAAS_DB_required")
        tenant_id = str(body.get("tenant_id") or "").strip()
        api_key = str(body.get("api_key") or "").strip()
        if not tenant_id:
            raise HTTPException(status_code=400, detail="missing_tenant_id")
        store = SqliteApiKeyStore(db_path)
        if not api_key:
            api_key = store.generate_key()
        store.upsert(api_key=api_key, tenant_id=tenant_id, status="active")
        return {"api_key": api_key, "tenant_id": tenant_id}

    @app.post("/v1/admin/api_keys/disable")
    async def admin_disable_api_key(body: Dict[str, Any], request: Request) -> Dict[str, Any]:
        _admin_guard(request)
        if not db_path:
            raise HTTPException(status_code=400, detail="MEMA_SAAS_DB_required")
        api_key = str(body.get("api_key") or "").strip()
        if not api_key:
            raise HTTPException(status_code=400, detail="missing_api_key")
        SqliteApiKeyStore(db_path).disable(api_key=api_key)
        return {"ok": True}

    @app.post("/v1/uploads/video")
    async def upload_video(file: UploadFile = File(...), tenant_id: str = Depends(_tenant_id)) -> Dict[str, Any]:
        max_bytes = int(os.getenv("MEMA_MAX_UPLOAD_BYTES", str(200 * 1024 * 1024)))
        allowed = {
            "video/mp4",
            "video/quicktime",
            "video/x-matroska",
            "video/webm",
            "application/octet-stream",
        }
        ctype = (file.content_type or "").lower()
        if ctype and ctype not in allowed:
            raise HTTPException(status_code=415, detail="unsupported_media_type")

        total = 0
        chunks: list[bytes] = []
        while True:
            chunk = await file.read(1024 * 1024)
            if not chunk:
                break
            total += len(chunk)
            if total > max_bytes:
                raise HTTPException(status_code=413, detail="upload_too_large")
            chunks.append(chunk)
        if hasattr(blob_store, "put_bytes_streaming"):
            blob = blob_store.put_bytes_streaming(  # type: ignore[attr-defined]
                tenant_id=tenant_id, kind="video", filename=file.filename, chunks=chunks
            )
        else:
            raw = b"".join(chunks)
            blob = blob_store.put_bytes(
                tenant_id=tenant_id,
                kind="video",
                content=raw,
                filename=file.filename,
            )
        return {"upload_id": blob.blob_id, "size_bytes": blob.size_bytes}

    @app.post("/v1/admin/uploads/cleanup")
    async def admin_cleanup_uploads(body: Dict[str, Any], request: Request) -> Dict[str, Any]:
        _admin_guard(request)
        seconds = float(body.get("older_than_seconds") or 7 * 24 * 3600)
        dry_run = bool(body.get("dry_run", True))
        if not hasattr(blob_store, "cleanup_older_than"):
            raise HTTPException(status_code=400, detail="blob_store_no_cleanup")
        return blob_store.cleanup_older_than(seconds=seconds, dry_run=dry_run)  # type: ignore[attr-defined]

    @app.put("/v1/persons/{person_id}")
    async def set_person_name(person_id: str, body: Dict[str, Any], tenant_id: str = Depends(_tenant_id)) -> Dict[str, Any]:
        if person_registry is None:
            raise HTTPException(status_code=400, detail="MEMA_SAAS_DB_required")
        manual_name = str(body.get("manual_name") or "").strip()
        if not manual_name:
            raise HTTPException(status_code=400, detail="missing_manual_name")
        rec = await person_registry.set_name(tenant_id=tenant_id, person_id=person_id, manual_name=manual_name)
        return {"person_id": rec.person_id, "manual_name": rec.manual_name, "updated_at": rec.updated_at}

    @app.get("/v1/persons/{person_id}")
    async def get_person_name(person_id: str, tenant_id: str = Depends(_tenant_id)) -> Dict[str, Any]:
        if person_registry is None:
            raise HTTPException(status_code=400, detail="MEMA_SAAS_DB_required")
        rec = await person_registry.get_name(tenant_id=tenant_id, person_id=person_id)
        if not rec:
            raise HTTPException(status_code=404, detail="person_not_named")
        return {"person_id": rec.person_id, "manual_name": rec.manual_name, "updated_at": rec.updated_at}

    @app.post("/v1/admin/identity/merge")
    async def admin_merge_persons(body: Dict[str, Any], request: Request, tenant_id: str = Depends(_tenant_id)) -> Dict[str, Any]:
        _admin_guard(request)
        if identity_registry is None:
            raise HTTPException(status_code=400, detail="MEMA_SAAS_DB_required")
        canonical = str(body.get("canonical_person_id") or "").strip()
        merged = str(body.get("merged_person_id") or "").strip()
        reason = str(body.get("reason") or "").strip()
        if not canonical or not merged:
            raise HTTPException(status_code=400, detail="missing_person_ids")
        dec = await identity_registry.merge(
            tenant_id=tenant_id,
            canonical_person_id=canonical,
            merged_person_id=merged,
            reason=reason,
        )
        return {
            "merge_id": dec.merge_id,
            "canonical_person_id": dec.canonical_person_id,
            "merged_person_id": dec.merged_person_id,
            "created_at": dec.created_at,
        }

    @app.post("/v1/admin/identity/rollback")
    async def admin_rollback_person(body: Dict[str, Any], request: Request, tenant_id: str = Depends(_tenant_id)) -> Dict[str, Any]:
        _admin_guard(request)
        if identity_registry is None:
            raise HTTPException(status_code=400, detail="MEMA_SAAS_DB_required")
        merged = str(body.get("merged_person_id") or "").strip()
        reason = str(body.get("reason") or "").strip()
        if not merged:
            raise HTTPException(status_code=400, detail="missing_merged_person_id")
        await identity_registry.rollback(tenant_id=tenant_id, merged_person_id=merged, reason=reason)
        return {"ok": True}

    @app.get("/v1/admin/identity/merges")
    async def admin_list_merges(request: Request, tenant_id: str = Depends(_tenant_id)) -> Any:
        _admin_guard(request)
        if identity_registry is None:
            raise HTTPException(status_code=400, detail="MEMA_SAAS_DB_required")
        return await identity_registry.list_merges(tenant_id=tenant_id)

    @app.get("/v1/identity/pending")
    async def list_pending_equivs(request: Request, tenant_id: str = Depends(_tenant_id)) -> Any:
        _admin_guard(request)
        return await _memory_client(tenant_id).equiv_pending_list(tenant_id=tenant_id)

    @app.post("/v1/identity/pending/{pending_id}/approve")
    async def approve_pending_equiv(pending_id: str, request: Request, tenant_id: str = Depends(_tenant_id)) -> Any:
        _admin_guard(request)
        return await _memory_client(tenant_id).equiv_approve(tenant_id=tenant_id, pending_id=pending_id)

    @app.post("/v1/identity/pending/{pending_id}/reject")
    async def reject_pending_equiv(pending_id: str, request: Request, tenant_id: str = Depends(_tenant_id)) -> Any:
        _admin_guard(request)
        return await _memory_client(tenant_id).equiv_reject(tenant_id=tenant_id, pending_id=pending_id)

    # ---- Read-only graph query proxy (simple SaaS mode) ----
    @app.get("/v1/graph/segments")
    async def graph_segments(
        tenant_id: str = Depends(_tenant_id),
        source_id: str | None = None,
        start: float | None = None,
        end: float | None = None,
        modality: str | None = None,
        limit: int = 100,
    ) -> Any:
        limit = max(1, min(int(limit), 500))
        return await _memory_client(tenant_id).segments(
            tenant_id=tenant_id,
            source_id=source_id,
            start=start,
            end=end,
            modality=modality,
            limit=limit,
        )

    @app.get("/v1/graph/entities/{entity_id}/timeline")
    async def graph_entity_timeline(entity_id: str, tenant_id: str = Depends(_tenant_id), limit: int = 200) -> Any:
        limit = max(1, min(int(limit), 500))
        return await _memory_client(tenant_id).entity_timeline(tenant_id=tenant_id, entity_id=entity_id, limit=limit)

    @app.get("/v1/graph/events")
    async def graph_events(
        tenant_id: str = Depends(_tenant_id),
        segment_id: str | None = None,
        entity_id: str | None = None,
        place_id: str | None = None,
        source_id: str | None = None,
        relation: str | None = None,
        layer: str | None = None,
        status: str | None = None,
        limit: int = 100,
    ) -> Any:
        limit = max(1, min(int(limit), 500))
        return await _memory_client(tenant_id).events(
            tenant_id=tenant_id,
            segment_id=segment_id,
            entity_id=entity_id,
            place_id=place_id,
            source_id=source_id,
            relation=relation,
            layer=layer,
            status=status,
            limit=limit,
        )

    @app.get("/v1/graph/events/{event_id}")
    async def graph_event_detail(event_id: str, tenant_id: str = Depends(_tenant_id)) -> Any:
        return await _memory_client(tenant_id).event_detail(tenant_id=tenant_id, event_id=event_id)

    @app.get("/v1/graph/places")
    async def graph_places(
        tenant_id: str = Depends(_tenant_id),
        name: str | None = None,
        segment_id: str | None = None,
        covers_timeslice: str | None = None,
        limit: int = 100,
    ) -> Any:
        limit = max(1, min(int(limit), 500))
        return await _memory_client(tenant_id).places(
            tenant_id=tenant_id,
            name=name,
            segment_id=segment_id,
            covers_timeslice=covers_timeslice,
            limit=limit,
        )

    @app.get("/v1/graph/places/{place_id}")
    async def graph_place_detail(place_id: str, tenant_id: str = Depends(_tenant_id)) -> Any:
        return await _memory_client(tenant_id).place_detail(tenant_id=tenant_id, place_id=place_id)

    @app.get("/v1/graph/timeslices")
    async def graph_timeslices(
        tenant_id: str = Depends(_tenant_id),
        kind: str | None = None,
        covers_segment: str | None = None,
        covers_event: str | None = None,
        limit: int = 100,
    ) -> Any:
        limit = max(1, min(int(limit), 500))
        return await _memory_client(tenant_id).timeslices(
            tenant_id=tenant_id,
            kind=kind,
            covers_segment=covers_segment,
            covers_event=covers_event,
            limit=limit,
        )

    @app.post("/v1/jobs/ingest", response_model=IngestJobResponse)
    async def create_ingest_job(req: IngestJobRequest, tenant_id: str = Depends(_tenant_id)):
        if not str(tenant_id or "").strip():
            raise HTTPException(status_code=400, detail="missing_tenant_id")
        video_path = req.video_path
        if req.upload_id:
            video_path = blob_store.resolve_path(tenant_id=tenant_id, blob_id=req.upload_id, kind="video")
            if not video_path:
                raise HTTPException(status_code=400, detail="upload_not_found")
        if not video_path:
            raise HTTPException(status_code=400, detail="missing_video_input")
        if not os.path.exists(video_path):
            raise HTTPException(status_code=400, detail="video_path_not_found")
        if use_default_pipeline and not memory_api_url:
            raise HTTPException(status_code=400, detail="MEMA_MEMORY_API_URL_required")

        payload = req.model_dump()
        payload["tenant_id"] = tenant_id
        rec = await job_store.create(tenant_id=tenant_id, payload=payload)
        await job_store.update(rec.job_id, status="running")

        person_name_overrides: Dict[str, str] = {}
        if person_registry is not None:
            person_name_overrides = await person_registry.get_all_names(tenant_id=tenant_id)
        person_id_map: Dict[str, str] = {}
        if identity_registry is not None:
            try:
                person_id_map = await identity_registry.get_active_redirects(tenant_id=tenant_id)
            except Exception:
                person_id_map = {}

        routing_ctx = _build_routing_ctx(
            cfg,
            tenant_id=tenant_id,
            video_path=video_path,
            run_id=req.run_id or rec.job_id,
            trace_id=req.trace_id,
            user_ids=req.user_ids,
            memory_domain=req.memory_domain,
        )
        routing_ctx["person_name_overrides"] = person_name_overrides
        routing_ctx["person_id_map"] = person_id_map

        async def _worker():
            try:
                res = await pipeline_runner(video_path, routing_ctx)
                await job_store.update(rec.job_id, status="succeeded", result=res)
            except Exception as e:  # pragma: no cover
                await job_store.update(rec.job_id, status="failed", error=str(e))

        asyncio.create_task(_worker())
        return IngestJobResponse(job_id=rec.job_id, status="running")

    @app.get("/v1/jobs/{job_id}", response_model=JobStatusResponse)
    async def get_job(job_id: str, tenant_id: str = Depends(_tenant_id)):
        rec = await job_store.get(job_id)
        if rec is None or rec.tenant_id != tenant_id:
            raise HTTPException(status_code=404, detail="job_not_found")
        return JobStatusResponse(
            job_id=rec.job_id,
            status=rec.status,
            tenant_id=rec.tenant_id,
            created_at=rec.created_at,
            updated_at=rec.updated_at,
            result=rec.result,
            error=rec.error,
        )

    return app


def main() -> None:  # pragma: no cover
    import uvicorn

    uvicorn.run(create_app(), host="0.0.0.0", port=int(os.getenv("PORT", "8082")))


if __name__ == "__main__":  # pragma: no cover
    main()
