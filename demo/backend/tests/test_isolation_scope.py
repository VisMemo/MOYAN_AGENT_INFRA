from __future__ import annotations

from demo.backend.app import _video_hash_from_bytes, _provisional_hash_from_url
from demo.backend.services.fast_agent import FastMemory


def test_video_hash_generators():
    h1 = _video_hash_from_bytes(b"abc")
    assert h1.startswith("vh::") and len(h1) >= 6
    h2 = _provisional_hash_from_url("https://example.com/path/to/video.mp4")
    assert h2.startswith("vh::")


class _StubMemoryService:
    def __init__(self):
        self.last_filters = None

    async def search(self, query: str, topk: int = 5, filters=None, expand_graph: bool = True, scope: str | None = None):  # type: ignore[no-untyped-def]
        self.last_filters = filters
        class _R:
            hits = []
        return _R()


import asyncio


def test_fastmemory_passes_memory_scope_into_filters():
    stub = _StubMemoryService()
    mem = FastMemory(stub)
    asyncio.get_event_loop().run_until_complete(
        mem.search("test", memory_domain="demo::local", run_id="job1", memory_scope="vh::abcd1234")
    )
    assert isinstance(stub.last_filters, dict)
    assert stub.last_filters.get("memory_scope") == "vh::abcd1234"

