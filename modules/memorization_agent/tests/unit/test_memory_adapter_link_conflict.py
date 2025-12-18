from __future__ import annotations

import asyncio


def test_memory_adapter_http_link_409_is_idempotent(monkeypatch):
    import httpx

    from modules.memorization_agent.adapters.memory_adapter import MemoryAdapter

    class _Resp:
        status_code = 409
        headers = {"content-type": "application/json"}

        def raise_for_status(self):  # pragma: no cover
            raise httpx.HTTPStatusError("conflict", request=None, response=None)

    class _Client:
        def __init__(self, *args, **kwargs) -> None:  # noqa: ANN001
            pass

        async def __aenter__(self):
            return self

        async def __aexit__(self, exc_type, exc, tb):  # noqa: ANN001
            return False

        async def post(self, url, json):  # noqa: ANN001
            return _Resp()

    monkeypatch.setattr(httpx, "AsyncClient", _Client)

    adapter = MemoryAdapter(mode="http", base_url="http://127.0.0.1:8000")
    # call internal helper directly to avoid network and focus on status handling
    out = asyncio.run(
        adapter._post_json_with_retries(  # type: ignore[attr-defined]  # noqa: SLF001
            "http://127.0.0.1:8000/link",
            {"src_id": "a", "dst_id": "b", "rel_type": "x"},
            endpoint="link",
            idem_key="k",
        )
    )
    assert out.get("ok") is True
    assert out.get("conflict") is True
