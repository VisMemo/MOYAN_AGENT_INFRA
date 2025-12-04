from __future__ import annotations

"""
Blob store adapters.

Provided adapters:
- FSBlobStore: local filesystem implementation
- S3BlobStore: S3/MinIO-compatible implementation（需要 boto3，或注入兼容 client）

Backwards compatibility helpers are kept:
- ensure_dir(path)
- save_bytes(root_dir, data, filename, subdir=None) -> str
- enforce_retention(root_dir, ttl_seconds=None, max_files=None, max_bytes=None) -> summary

Notes
- MinIO 通过 S3 兼容接口适配（传入 endpoint_url、access_key、secret_key）。
- 指标上报由调用方负责；本模块仅在可能时尝试弱依赖的 metrics.inc。
"""

import os
from typing import Optional, List, Tuple, Dict, Any
import time


def ensure_dir(path: str) -> None:
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass


def save_bytes(root_dir: str, data: bytes, filename: str, *, subdir: Optional[str] = None) -> str:
    d = os.path.join(root_dir, subdir) if subdir else root_dir
    ensure_dir(d)
    fp = os.path.join(d, filename)
    with open(fp, "wb") as f:
        f.write(data)
    return fp


def _list_files(root_dir: str) -> List[Tuple[str, float, int]]:
    out: List[Tuple[str, float, int]] = []
    try:
        for name in os.listdir(root_dir):
            p = os.path.join(root_dir, name)
            try:
                st = os.stat(p)
                out.append((p, float(st.st_mtime), int(st.st_size)))
            except Exception:
                continue
    except Exception:
        pass
    return out


def enforce_retention(root_dir: str, *, ttl_seconds: Optional[int] = None, max_files: Optional[int] = None, max_bytes: Optional[int] = None) -> Dict[str, int]:
    """Delete files in root_dir exceeding TTL/max_files/max_bytes.

    Returns a summary: {"deleted": N, "remaining": M}
    """
    ensure_dir(root_dir)
    files = _list_files(root_dir)
    now = time.time()
    deleted = 0
    # TTL first
    if ttl_seconds and ttl_seconds > 0:
        keep: List[Tuple[str, float, int]] = []
        for p, mtime, size in files:
            if now - mtime > ttl_seconds:
                try:
                    os.remove(p)
                    deleted += 1
                except Exception:
                    pass
            else:
                keep.append((p, mtime, size))
        files = keep
    # Max files
    if max_files and max_files > 0 and len(files) > max_files:
        # delete oldest first
        files.sort(key=lambda x: x[1])
        excess = len(files) - max_files
        for p, _t, _s in files[:excess]:
            try:
                os.remove(p)
                deleted += 1
            except Exception:
                pass
        files = files[excess:]
    # Max bytes
    if max_bytes and max_bytes > 0:
        total = sum(s for _p, _t, s in files)
        if total > max_bytes:
            # delete oldest until under cap
            files.sort(key=lambda x: x[1])
            idx = 0
            while total > max_bytes and idx < len(files):
                p, _t, s = files[idx]
                try:
                    os.remove(p)
                    deleted += 1
                    total -= s
                except Exception:
                    pass
                idx += 1
            files = files[idx:]
    # optional metrics
    try:  # weak dependency
        from modules.memory.application.metrics import inc as _inc
        _inc("blob_retention_deletes_total", int(deleted))
    except Exception:
        pass
    return {"deleted": deleted, "remaining": len(files)}


# ---- New class-based adapters ----

class BlobStoreBase:
    def __init__(self, settings: Dict[str, Any] | None = None) -> None:
        self.settings = settings or {}

    def save_bytes(self, data: bytes, filename: str, *, subdir: Optional[str] = None) -> str:
        raise NotImplementedError

    def get_url(self, key_or_path: str) -> str:
        """Return an accessible URL or path for the saved object."""
        return key_or_path

    def enforce_retention(self, *, ttl_seconds: Optional[int] = None, max_files: Optional[int] = None, max_bytes: Optional[int] = None) -> Dict[str, int]:
        raise NotImplementedError


class FSBlobStore(BlobStoreBase):
    """Filesystem-backed blob store.

    settings:
      - root_dir: base directory (required)
      - base_url: optional, prefix to convert paths into URLs
    """

    def __init__(self, settings: Dict[str, Any] | None = None) -> None:
        super().__init__(settings)
        self.root_dir = str((self.settings or {}).get("root_dir") or ".artifacts")
        self.base_url = (self.settings or {}).get("base_url")
        ensure_dir(self.root_dir)

    def save_bytes(self, data: bytes, filename: str, *, subdir: Optional[str] = None) -> str:
        path = save_bytes(self.root_dir, data, filename, subdir=subdir)
        # optional metrics
        try:
            from modules.memory.application.metrics import inc as _inc, add as _add
            _inc("blob_saved_total", 1)
            _add("blob_saved_bytes_total", float(len(data)))
        except Exception:
            pass
        return path

    def get_url(self, key_or_path: str) -> str:
        if self.base_url:
            # Attempt to compute relative path under root_dir
            try:
                rel = os.path.relpath(key_or_path, self.root_dir)
            except Exception:
                rel = key_or_path
            return f"{self.base_url.rstrip('/')}/{rel.lstrip('./')}"
        return key_or_path

    def enforce_retention(self, *, ttl_seconds: Optional[int] = None, max_files: Optional[int] = None, max_bytes: Optional[int] = None) -> Dict[str, int]:
        return enforce_retention(self.root_dir, ttl_seconds=ttl_seconds, max_files=max_files, max_bytes=max_bytes)


class S3BlobStore(BlobStoreBase):
    """S3/MinIO-compatible blob store.

    settings:
      - bucket: bucket name
      - prefix: key prefix (e.g., "memorization/thumbnails/")
      - region: region name (optional)
      - endpoint_url: custom endpoint for MinIO (optional)
      - access_key, secret_key: credentials (optional, falls back to env/instance)
      - sign_expire_seconds: presigned URL expiration seconds (default 900)
      - client: optional boto3-like client injection for testing
    """

    def __init__(self, settings: Dict[str, Any] | None = None) -> None:
        super().__init__(settings)
        s = self.settings or {}
        self.bucket = str(s.get("bucket") or "")
        self.prefix = str(s.get("prefix") or "").lstrip("/")
        self.sign_exp = int(s.get("sign_expire_seconds", 900))
        self.public_base_url = s.get("public_base_url")  # optional CDN/base URL
        client = s.get("client")
        if client is not None:
            self._s3 = client
        else:
            # lazy client creation via boto3 when available
            try:
                import boto3  # type: ignore
                kwargs: Dict[str, Any] = {}
                if s.get("region"):
                    kwargs["region_name"] = s.get("region")
                if s.get("endpoint_url"):
                    kwargs["endpoint_url"] = s.get("endpoint_url")
                if s.get("access_key") and s.get("secret_key"):
                    kwargs["aws_access_key_id"] = s.get("access_key")
                    kwargs["aws_secret_access_key"] = s.get("secret_key")
                self._s3 = boto3.client("s3", **kwargs)  # type: ignore
            except Exception as e:
                raise RuntimeError("S3BlobStore requires boto3 or an injected client") from e

    def _key(self, filename: str, *, subdir: Optional[str] = None) -> str:
        parts = [self.prefix.rstrip("/")] if self.prefix else []
        if subdir:
            parts.append(str(subdir).strip("/"))
        parts.append(filename)
        key = "/".join([p for p in parts if p])
        return key

    def save_bytes(self, data: bytes, filename: str, *, subdir: Optional[str] = None) -> str:
        key = self._key(filename, subdir=subdir)
        # ContentType is optional; caller may not always save images
        try:
            self._s3.put_object(Bucket=self.bucket, Key=key, Body=data)
        except Exception as e:
            raise RuntimeError(f"s3 put_object failed for key={key}") from e
        # optional metrics
        try:
            from modules.memory.application.metrics import inc as _inc, add as _add
            _inc("blob_saved_total", 1)
            _add("blob_saved_bytes_total", float(len(data)))
        except Exception:
            pass
        return self.get_url(key)

    def get_url(self, key_or_path: str) -> str:
        key = key_or_path
        # strip potential leading slashes
        key = key.lstrip("/")
        if self.public_base_url:
            return f"{str(self.public_base_url).rstrip('/')}/{key}"
        try:
            return self._s3.generate_presigned_url(
                ClientMethod="get_object",
                Params={"Bucket": self.bucket, "Key": key},
                ExpiresIn=int(self.sign_exp),
            )
        except Exception as e:
            raise RuntimeError("s3 presign failed") from e

    def _list_objects(self) -> List[Dict[str, Any]]:
        """List all objects under prefix, following pagination tokens."""
        prefix = self.prefix.rstrip("/") + "/" if self.prefix else ""
        out: List[Dict[str, Any]] = []
        continuation_token: Optional[str] = None
        while True:
            kwargs: Dict[str, Any] = {"Bucket": self.bucket, "Prefix": prefix}
            if continuation_token:
                kwargs["ContinuationToken"] = continuation_token
            try:
                resp = self._s3.list_objects_v2(**kwargs)
            except Exception as e:
                raise RuntimeError("s3 list_objects_v2 failed") from e

            contents = resp.get("Contents") or []
            for it in contents:
                try:
                    out.append(
                        {
                            "Key": it.get("Key"),
                            "LastModified": it.get("LastModified"),
                            "Size": int(it.get("Size", 0)),
                        }
                    )
                except Exception:
                    continue

            if not resp.get("IsTruncated"):
                break
            continuation_token = resp.get("NextContinuationToken")
            if not continuation_token:
                break
        return out

    def enforce_retention(self, *, ttl_seconds: Optional[int] = None, max_files: Optional[int] = None, max_bytes: Optional[int] = None) -> Dict[str, int]:
        # Collect objects under prefix
        objs = self._list_objects()
        deleted = 0
        # Normalize timestamps
        now = time.time()
        items: List[Tuple[str, float, int]] = []
        for it in objs:
            key = str(it.get("Key"))
            lm = it.get("LastModified")
            ts = None
            if hasattr(lm, "timestamp"):
                try:
                    ts = float(lm.timestamp())
                except Exception:
                    ts = None
            if ts is None:
                # fallback to now for unknown
                ts = now
            size = int(it.get("Size") or 0)
            items.append((key, ts, size))
        # TTL
        keep: List[Tuple[str, float, int]] = items
        if ttl_seconds and ttl_seconds > 0:
            keep = []
            for key, ts, size in items:
                if now - ts > ttl_seconds:
                    try:
                        self._s3.delete_object(Bucket=self.bucket, Key=key)
                        deleted += 1
                    except Exception:
                        pass
                else:
                    keep.append((key, ts, size))
        items = keep
        # Max files
        if max_files and max_files > 0 and len(items) > max_files:
            items.sort(key=lambda x: x[1])
            excess = len(items) - max_files
            for key, _ts, _sz in items[:excess]:
                try:
                    self._s3.delete_object(Bucket=self.bucket, Key=key)
                    deleted += 1
                except Exception:
                    pass
            items = items[excess:]
        # Max bytes
        if max_bytes and max_bytes > 0:
            total = sum(s for _k, _t, s in items)
            if total > max_bytes:
                items.sort(key=lambda x: x[1])
                idx = 0
                while total > max_bytes and idx < len(items):
                    key, _ts, size = items[idx]
                    try:
                        self._s3.delete_object(Bucket=self.bucket, Key=key)
                        deleted += 1
                        total -= size
                    except Exception:
                        pass
                    idx += 1
                items = items[idx:]
        # optional metrics
        try:
            from modules.memory.application.metrics import inc as _inc
            _inc("blob_retention_deletes_total", int(deleted))
        except Exception:
            pass
        return {"deleted": deleted, "remaining": len(items)}


def build_blob_store(config: Dict[str, Any] | None, *, default_fs_dir: str, default_base_url: Optional[str] = None) -> BlobStoreBase:
    """Factory: build a blob store from config.

    Expected config structure:
      {
        "kind": "fs"|"s3",  # default fs
        "fs": {"root_dir": "...", "base_url": "..."},
        "s3": {"bucket": "...", "prefix": "...", "region": "...", "endpoint_url": "...",
                "access_key": "...", "secret_key": "...", "public_base_url": "...", "sign_expire_seconds": 900}
      }
    """
    cfg = config or {}
    kind = str(cfg.get("kind", "fs")).lower()
    if kind == "s3" or kind == "minio":
        return S3BlobStore(cfg.get("s3") or cfg)
    # fs default
    fs_cfg = dict(cfg.get("fs") or {})
    if not fs_cfg.get("root_dir"):
        fs_cfg["root_dir"] = default_fs_dir
    if default_base_url and not fs_cfg.get("base_url"):
        fs_cfg["base_url"] = default_base_url
    return FSBlobStore(fs_cfg)
