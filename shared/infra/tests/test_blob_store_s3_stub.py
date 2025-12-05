from __future__ import annotations

import time
from typing import Dict, Any, List

from modules.shared.infra.blob_store import S3BlobStore


class _FakeS3Client:
    def __init__(self) -> None:
        self._objs: Dict[str, Dict[str, Any]] = {}
        self._bucket = "test"

    def put_object(self, Bucket: str, Key: str, Body: bytes) -> None:  # noqa: N803
        assert Bucket == self._bucket
        self._objs[Key] = {
            "Body": bytes(Body),
            "LastModified": _FakeTime(time.time()),
            "Size": len(Body),
        }

    def generate_presigned_url(self, ClientMethod: str, Params: Dict[str, Any], ExpiresIn: int) -> str:  # noqa: N803
        assert ClientMethod == "get_object"
        return f"https://fake.s3/{Params['Bucket']}/{Params['Key']}?exp={int(ExpiresIn)}"

    def list_objects_v2(self, Bucket: str, Prefix: str):  # noqa: N803
        assert Bucket == self._bucket
        contents: List[Dict[str, Any]] = []
        for k, v in self._objs.items():
            if not k.startswith(Prefix):
                continue
            contents.append({
                "Key": k,
                "LastModified": v["LastModified"],
                "Size": v["Size"],
            })
        return {"Contents": contents}

    def delete_object(self, Bucket: str, Key: str):  # noqa: N803
        assert Bucket == self._bucket
        self._objs.pop(Key, None)


class _FakeTime:
    def __init__(self, ts: float) -> None:
        self._ts = float(ts)

    def timestamp(self) -> float:
        return self._ts


def test_s3blobstore_with_fake_client_retention_and_url():
    fake = _FakeS3Client()
    store = S3BlobStore({
        "bucket": "test",
        "prefix": "memorization/thumbnails",
        "client": fake,
        "sign_expire_seconds": 600,
    })
    # Save two objects
    u1 = store.save_bytes(b"hello", "a.jpg")
    u2 = store.save_bytes(b"world!!!", "b.jpg")
    assert "https://fake.s3/test/memorization/thumbnails/a.jpg" in u1
    assert "https://fake.s3/test/memorization/thumbnails/b.jpg" in u2
    # Enforce retention by max_files=1 (delete oldest)
    summary = store.enforce_retention(ttl_seconds=None, max_files=1, max_bytes=None)
    assert summary["remaining"] == 1
    # Now enforce by max_bytes small to delete the remaining if larger than cap
    summary2 = store.enforce_retention(ttl_seconds=None, max_files=None, max_bytes=1)
    assert summary2["remaining"] in (0, 1)

