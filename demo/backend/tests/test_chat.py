from __future__ import annotations

from fastapi.testclient import TestClient
from demo.backend.app import app


def test_chat_placeholder():
    client = TestClient(app)
    r = client.post("/api/chat", json={"message": "你好"})
    assert r.status_code == 200
    data = r.json()
    assert "answer" in data and data["answer"].startswith("[demo placeholder]")
    assert isinstance(data.get("trace"), list)

