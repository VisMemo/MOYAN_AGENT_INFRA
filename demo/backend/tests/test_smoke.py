from __future__ import annotations

from fastapi.testclient import TestClient
from demo.backend.app import app


def test_create_job_without_payload():
    client = TestClient(app)
    r = client.post("/api/video_jobs", json={})
    assert r.status_code == 400


def test_create_job_with_url():
    client = TestClient(app)
    r = client.post("/api/video_jobs", json={"video_url": "file:///tmp/demo.mp4"})
    assert r.status_code == 200
    job_id = r.json()["job_id"]

    r2 = client.get(f"/api/video_jobs/{job_id}/status")
    assert r2.status_code == 200


def test_create_job_with_upload():
    client = TestClient(app)
    files = {"file": ("demo.mp4", b"\x00\x00", "application/octet-stream")}
    r = client.post("/api/video_jobs/upload", files=files)
    assert r.status_code == 200
    job_id = r.json()["job_id"]
    r2 = client.get(f"/api/video_jobs/{job_id}/status")
    assert r2.status_code == 200
