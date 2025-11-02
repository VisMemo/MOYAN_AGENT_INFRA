from __future__ import annotations

from typing import Any, Dict

import asyncio
import json

from modules.memory.infra.qdrant_store import QdrantStore
from modules.memory.contracts.memory_models import MemoryEntry


def test_search_dedup_prefers_higher_score(monkeypatch):
    settings: Dict[str, Any] = {
        "host": "127.0.0.1",
        "port": 6333,
        "collections": {"text": "memory_text", "clip_image": "memory_clip_image"},
        "embedding": {"dim": 4, "clip_image": {"dim": 4}},
    }
    store = QdrantStore(settings)

    # embed functions return trivial vectors
    store.embed_text = lambda q: [0.1, 0.2, 0.3, 0.4]
    store.embed_clip_image = lambda q: [0.4, 0.3, 0.2, 0.1]

    class _Resp:
        def __init__(self, data):
            self._data = data
            self.status_code = 200
        def json(self):
            return self._data
        def raise_for_status(self):
            return None

    # Simulate Qdrant search with same id in both modalities, different scores
    def fake_post(url: str, json: Dict[str, Any], timeout: int = 10):
        if "/memory_text/" in url:
            data = {"result": [{"id": "X", "score": 0.5, "payload": MemoryEntry(kind="semantic", modality="text", contents=["a"], metadata={}).model_dump()}]}
            return _Resp(data)
        if "/memory_clip_image/" in url:
            data = {"result": [{"id": "X", "score": 0.8, "payload": MemoryEntry(kind="semantic", modality="image", contents=["url://thumb"], metadata={}).model_dump()}]}
            return _Resp(data)
        return _Resp({"result": []})

    store.session.post = fake_post  # type: ignore

    res = asyncio.get_event_loop().run_until_complete(store.search_vectors("q", {"modality": ["text", "clip_image"]}, topk=5))
    assert res and len(res) == 1  # deduped by id
    assert abs(float(res[0]["score"]) - 0.8) < 1e-6


def test_upsert_raises_on_dim_mismatch(monkeypatch):
    settings: Dict[str, Any] = {
        "host": "127.0.0.1",
        "port": 6333,
        "collections": {"image": "memory_image"},
        "embedding": {"dim": 1536, "image": {"dim": 512}},
    }
    store = QdrantStore(settings)

    # prevent real network
    class _Resp:
        def raise_for_status(self):
            return None
    store.session.put = lambda url, json, timeout=60: _Resp()  # type: ignore

    e = MemoryEntry(kind="semantic", modality="image", contents=["img://"], vectors={"image": [0.1] * 128}, metadata={})
    try:
        asyncio.get_event_loop().run_until_complete(store.upsert_vectors([e]))
        assert False, "expected vector_dim_mismatch"
    except RuntimeError as ex:
        assert "vector_dim_mismatch" in str(ex)


def test_ensure_collections_success(monkeypatch):
    settings: Dict[str, Any] = {
        "host": "127.0.0.1",
        "port": 6333,
        "collections": {"text": "memory_text"},
        "embedding": {"dim": 3},
    }
    store = QdrantStore(settings)

    class _Resp:
        status_code = 200
        def raise_for_status(self):
            return None

    store.session.put = lambda url, json, timeout=10: _Resp()  # type: ignore

    asyncio.get_event_loop().run_until_complete(store.ensure_collections())


def test_only_text_compat(monkeypatch):
    settings: Dict[str, Any] = {
        "host": "127.0.0.1",
        "port": 6333,
        "collections": {"text": "memory_text"},
        "embedding": {"dim": 4},
    }
    store = QdrantStore(settings)
    store.embed_text = lambda q: [0.1, 0.2, 0.3, 0.4]

    class _Resp:
        def __init__(self, data):
            self._data = data
            self.status_code = 200
        def json(self):
            return self._data
        def raise_for_status(self):
            return None

    def fake_post(url: str, json: Dict[str, Any], timeout: int = 10):
        data = {"result": [{"id": "T1", "score": 0.6, "payload": MemoryEntry(kind="semantic", modality="text", contents=["x"], metadata={}).model_dump()}]}
        return _Resp(data)

    store.session.post = fake_post  # type: ignore
    res = asyncio.get_event_loop().run_until_complete(store.search_vectors("hello", {}, topk=3))
    assert res and res[0]["id"] == "T1"

