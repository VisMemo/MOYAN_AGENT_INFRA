from __future__ import annotations

import asyncio
import time
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

from modules.memorization_agent.adapters.blob_store import LocalBlobStore
from modules.memorization_agent.adapters.job_store import InMemoryJobStore
from modules.memorization_agent.adapters.sqlite_person_registry import SqlitePersonRegistry
from modules.memorization_agent.api.saas_server import TenantAuth, create_app


@pytest.mark.unit
def test_saas_auth_required(tmp_path):
    async def runner(_p: str, _r: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True}

    app = create_app(
        auth=TenantAuth({"k1": "t1"}),
        job_store=InMemoryJobStore(),
        blob_store=LocalBlobStore(str(tmp_path / "uploads")),
        pipeline_runner=runner,  # never used (auth should fail before handler)
        cfg={},
    )
    client = TestClient(app)
    r = client.get("/v1/jobs/does-not-exist")
    assert r.status_code == 401


@pytest.mark.unit
def test_saas_job_lifecycle_success(tmp_path, monkeypatch):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")

    async def runner(_video_path: str, _routing_ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True}

    app = create_app(
        auth=TenantAuth({"k1": "tenant_a"}),
        job_store=InMemoryJobStore(),
        blob_store=LocalBlobStore(str(tmp_path / "uploads")),
        pipeline_runner=runner,
        cfg={},
    )
    client = TestClient(app)

    r = client.post(
        "/v1/jobs/ingest",
        headers={"x-api-key": "k1"},
        json={"video_path": str(video), "user_ids": ["u1"], "memory_domain": "demo"},
    )
    assert r.status_code == 200
    job_id = r.json()["job_id"]

    for _ in range(50):
        s = client.get(f"/v1/jobs/{job_id}", headers={"x-api-key": "k1"})
        assert s.status_code == 200
        if s.json()["status"] == "succeeded":
            assert s.json()["result"] == {"ok": True}
            return
        time.sleep(0.01)

    raise AssertionError("job did not succeed in time")


@pytest.mark.unit
def test_saas_job_tenant_isolation(tmp_path):
    video = tmp_path / "a.mp4"
    video.write_bytes(b"x")

    async def runner(_video_path: str, _routing_ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True}

    store = InMemoryJobStore()
    app = create_app(
        auth=TenantAuth({"k1": "tenant_a", "k2": "tenant_b"}),
        job_store=store,
        blob_store=LocalBlobStore(str(tmp_path / "uploads")),
        pipeline_runner=runner,
        cfg={},
    )
    client = TestClient(app)

    r = client.post("/v1/jobs/ingest", headers={"x-api-key": "k1"}, json={"video_path": str(video)})
    job_id = r.json()["job_id"]

    other = client.get(f"/v1/jobs/{job_id}", headers={"x-api-key": "k2"})
    assert other.status_code == 404


@pytest.mark.unit
def test_saas_upload_then_ingest(tmp_path):
    async def runner(_video_path: str, _routing_ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True}

    app = create_app(
        auth=TenantAuth({"k1": "tenant_a"}),
        job_store=InMemoryJobStore(),
        blob_store=LocalBlobStore(str(tmp_path / "uploads")),
        pipeline_runner=runner,
        cfg={},
    )
    client = TestClient(app)

    r = client.post(
        "/v1/uploads/video",
        headers={"x-api-key": "k1"},
        files={"file": ("a.mp4", b"123", "video/mp4")},
    )
    assert r.status_code == 200
    upload_id = r.json()["upload_id"]

    r2 = client.post("/v1/jobs/ingest", headers={"x-api-key": "k1"}, json={"upload_id": upload_id})
    assert r2.status_code == 200


@pytest.mark.unit
def test_saas_person_naming_roundtrip(tmp_path):
    async def runner(_video_path: str, _routing_ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True}

    reg = SqlitePersonRegistry(str(tmp_path / "saas.db"))
    app = create_app(
        auth=TenantAuth({"k1": "tenant_a"}),
        job_store=InMemoryJobStore(),
        blob_store=LocalBlobStore(str(tmp_path / "uploads")),
        person_registry=reg,
        pipeline_runner=runner,
        cfg={},
    )
    client = TestClient(app)

    r = client.put(
        "/v1/persons/person::tenant_a::char_A",
        headers={"x-api-key": "k1"},
        json={"manual_name": "Jian"},
    )
    assert r.status_code == 200
    g = client.get("/v1/persons/person::tenant_a::char_A", headers={"x-api-key": "k1"})
    assert g.status_code == 200
    assert g.json()["manual_name"] == "Jian"
