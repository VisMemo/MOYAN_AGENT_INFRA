from __future__ import annotations

import datetime as dt
from typing import Any, Dict, List, Optional

from modules.shared.infra.blob_store import S3BlobStore


class _FakeS3Client:
    def __init__(self, pages: List[Dict[str, Any]]) -> None:
        self._pages = pages
        self.calls: List[Dict[str, Any]] = []
        self.deleted: List[str] = []

    def list_objects_v2(self, **kwargs: Any) -> Dict[str, Any]:
        token = kwargs.get("ContinuationToken")
        self.calls.append(kwargs)
        for page in self._pages:
            if page.get("request_token") == token:
                resp = dict(page)
                resp.pop("request_token", None)
                return resp
        raise AssertionError(f"unexpected continuation token {token}")

    def delete_object(self, Bucket: str, Key: str) -> None:  # noqa: N802
        self.deleted.append(Key)


def _page(
    contents: List[Dict[str, Any]],
    *,
    request_token: Optional[str] = None,
    next_token: Optional[str] = None,
    truncated: bool = False,
) -> Dict[str, Any]:
    resp: Dict[str, Any] = {"Contents": contents, "IsTruncated": truncated, "request_token": request_token}
    if next_token:
        resp["NextContinuationToken"] = next_token
    return resp


def test_list_objects_follows_pagination_tokens() -> None:
    now = dt.datetime.now()
    pages = [
        _page(
            [
                {"Key": "pref/a", "LastModified": now, "Size": 1},
                {"Key": "pref/b", "LastModified": now, "Size": 2},
            ],
            next_token="page-2",
            truncated=True,
        ),
        _page(
            [
                {"Key": "pref/c", "LastModified": now, "Size": 3},
                {"Key": "pref/d", "LastModified": now, "Size": 4},
            ],
            request_token="page-2",
        ),
    ]
    client = _FakeS3Client(pages)
    store = S3BlobStore({"bucket": "b", "prefix": "pref", "client": client})

    objs = store._list_objects()

    assert len(objs) == 4
    assert client.calls[0]["Prefix"] == "pref/"
    assert client.calls[0].get("ContinuationToken") is None
    assert client.calls[1].get("ContinuationToken") == "page-2"


def test_enforce_retention_covers_paginated_objects() -> None:
    base = dt.datetime(2024, 1, 1, 0, 0, 0)
    contents = [
        {"Key": "pref/older", "LastModified": base, "Size": 5},
    ]
    page_two = [
        {"Key": "pref/oldest", "LastModified": base - dt.timedelta(days=1), "Size": 5},
        {"Key": "pref/new", "LastModified": base + dt.timedelta(days=1), "Size": 5},
    ]
    pages = [
        _page(contents, next_token="next", truncated=True),
        _page(page_two, request_token="next"),
    ]
    client = _FakeS3Client(pages)
    store = S3BlobStore({"bucket": "b", "prefix": "pref", "client": client})

    summary = store.enforce_retention(max_files=2)

    assert summary == {"deleted": 1, "remaining": 2}
    assert "pref/oldest" in client.deleted
    # Oldest was on second page; ensure we paged through rather than stopping at first page
    assert len(client.calls) == 2
