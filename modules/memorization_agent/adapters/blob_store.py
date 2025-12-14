from __future__ import annotations

import os
import time
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Optional, Protocol


@dataclass(frozen=True)
class StoredBlob:
    blob_id: str
    tenant_id: str
    kind: str
    path: str
    size_bytes: int
    created_at: float


class BlobStore(Protocol):
    def put_bytes(
        self,
        *,
        tenant_id: str,
        kind: str,
        content: bytes,
        filename: Optional[str] = None,
    ) -> StoredBlob: ...

    def resolve_path(self, *, tenant_id: str, blob_id: str, kind: str) -> Optional[str]: ...


class LocalBlobStore:
    def __init__(self, root_dir: str) -> None:
        self._root = Path(root_dir)
        self._root.mkdir(parents=True, exist_ok=True)

    def put_bytes(
        self,
        *,
        tenant_id: str,
        kind: str,
        content: bytes,
        filename: Optional[str] = None,
    ) -> StoredBlob:
        now = time.time()
        blob_id = uuid.uuid4().hex

        safe_tenant = tenant_id.replace("/", "_")
        safe_kind = kind.replace("/", "_")
        tenant_dir = self._root / safe_tenant / safe_kind
        tenant_dir.mkdir(parents=True, exist_ok=True)

        ext = ""
        if filename:
            _, ext = os.path.splitext(filename)
        path = tenant_dir / f"{blob_id}{ext}"
        path.write_bytes(content)

        return StoredBlob(
            blob_id=blob_id,
            tenant_id=tenant_id,
            kind=kind,
            path=str(path),
            size_bytes=len(content),
            created_at=now,
        )

    def resolve_path(self, *, tenant_id: str, blob_id: str, kind: str) -> Optional[str]:
        safe_tenant = tenant_id.replace("/", "_")
        safe_kind = kind.replace("/", "_")
        tenant_dir = self._root / safe_tenant / safe_kind
        if not tenant_dir.exists():
            return None
        matches = list(tenant_dir.glob(f"{blob_id}*"))
        if not matches:
            return None
        return str(matches[0])

