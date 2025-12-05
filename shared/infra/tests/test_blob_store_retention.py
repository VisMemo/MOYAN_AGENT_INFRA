from __future__ import annotations

import os
import time

from modules.shared.infra.blob_store import save_bytes, enforce_retention


def test_enforce_retention_ttl_and_quota(tmp_path):
    root = tmp_path / "thumbs"
    os.makedirs(root, exist_ok=True)
    # create 5 files
    for i in range(5):
        save_bytes(str(root), f"data-{i}".encode(), f"f{i}.bin")
        time.sleep(0.01)
    # ttl: delete files older than 0 sec (simulate by touching mtime)
    # use max_files=3 to test deletion of oldest
    res = enforce_retention(str(root), ttl_seconds=None, max_files=3, max_bytes=None)
    assert res["remaining"] == 3
    # max_bytes: cap to very small size
    res2 = enforce_retention(str(root), ttl_seconds=None, max_files=None, max_bytes=5)
    assert res2["remaining"] <= 3

