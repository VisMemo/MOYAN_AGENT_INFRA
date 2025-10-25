from __future__ import annotations

import os
import time
import uuid
import requests
import pytest


BASE = os.getenv("MEMORY_API_BASE", "http://127.0.0.1:8000")


def _health() -> dict:
    try:
        r = requests.get(f"{BASE}/health", timeout=5)
        if r.status_code != 200:
            return {"status": "bad", "code": r.status_code}
        return r.json() or {}
    except Exception as e:
        return {"status": "bad", "error": str(e)}


def _ensure_collections():
    r = requests.post(f"{BASE}/admin/ensure_collections", timeout=15)
    assert r.status_code == 200


def _config_graph(rel_whitelist: list[str], **kw):
    payload = {"rel_whitelist": rel_whitelist}
    payload.update(kw)
    r = requests.post(f"{BASE}/config/graph", json=payload, timeout=10)
    assert r.status_code == 200


def _write_entries(entries: list[dict]) -> None:
    r = requests.post(f"{BASE}/write", json={"entries": entries}, timeout=20)
    assert r.status_code == 200, r.text


def _link(src: str, dst: str, rel: str, *, confirm: bool | None = None, weight: float | None = None) -> requests.Response:
    payload = {"src_id": src, "dst_id": dst, "rel_type": rel}
    if confirm is not None:
        payload["confirm"] = confirm
    if weight is not None:
        payload["weight"] = weight
    return requests.post(f"{BASE}/link", json=payload, timeout=10)


def _diag_neighbors(seed_id: str, rels: list[str]) -> list:
    r = requests.post(
        f"{BASE}/admin/diag_neighbors",
        json={
            "seed_id": seed_id,
            "rel_whitelist": rels,
            "max_hops": 1,
            "cap": 20,
        },
        timeout=10,
    )
    assert r.status_code == 200, r.text
    data = r.json() or {}
    return (data.get("neighbors") or {}).get(seed_id, [])


def _scope(user: str = "u", dom: str = "d", run: str | None = None) -> dict:
    return {"user_id": [user], "memory_domain": dom, "run_id": run or ("t-" + uuid.uuid4().hex[:8])}


def _id(prefix: str) -> str:
    return str(uuid.uuid4())


@pytest.mark.skipif(_health().get("graph", {}).get("status") != "ok", reason="Memory API graph not ready")
def test_api_equivalence_neighbors_with_whitelist():
    _ensure_collections()
    # include equivalence, strict scope restrictions ok since diag ignores them
    _config_graph(["equivalence"])  # keep other defaults

    sc = _scope("api_u", "api_d")
    ida, idb = _id("A"), _id("B")
    entries = [
        {
            "id": ida,
            "kind": "semantic",
            "modality": "text",
            "contents": ["api seed one"],
            "vectors": {"text": [0.0] * 1536},
            "metadata": sc,
        },
        {
            "id": idb,
            "kind": "semantic",
            "modality": "text",
            "contents": ["api seed two"],
            "vectors": {"text": [0.0] * 1536},
            "metadata": sc,
        },
    ]
    _write_entries(entries)
    # link requires confirm
    r_fail = _link(ida, idb, "equivalence", confirm=False)
    assert r_fail.status_code in (400, 409)
    r_ok = _link(ida, idb, "equivalence", confirm=True)
    assert r_ok.status_code == 200

    nbrs = _diag_neighbors(ida, ["EQUIVALENCE"])
    assert len(nbrs) > 0, "expected neighbors via EQUIVALENCE"


@pytest.mark.skipif(_health().get("graph", {}).get("status") != "ok", reason="Memory API graph not ready")
def test_api_reltype_excludes_when_whitelist_excludes():
    _ensure_collections()
    _config_graph(["describes", "temporal_next"])  # exclude equivalence

    sc = _scope("api_u2", "api_d2")
    ida, idb = _id("X"), _id("Y")
    entries = [
        {
            "id": ida,
            "kind": "semantic",
            "modality": "text",
            "contents": ["alpha"],
            "vectors": {"text": [0.0] * 1536},
            "metadata": sc,
        },
        {
            "id": idb,
            "kind": "semantic",
            "modality": "text",
            "contents": ["beta"],
            "vectors": {"text": [0.0] * 1536},
            "metadata": sc,
        },
    ]
    _write_entries(entries)
    _link(ida, idb, "equivalence", confirm=True)

    # diag_neighbors uses explicit whitelist; pass DESCRIBES only to simulate config effect on relation filtering
    nbrs = _diag_neighbors(ida, ["DESCRIBES"])  # excludes EQUIVALENCE
    assert len(nbrs) == 0, "neighbors should be empty when relation excluded from whitelist"


@pytest.mark.skipif(_health().get("graph", {}).get("status") != "ok", reason="Memory API graph not ready")
def test_api_describes_neighbors():
    _ensure_collections()
    _config_graph(["describes"])  # include describes

    sc = _scope("api_u3", "api_d3")
    ida, idb = _id("D1"), _id("D2")
    entries = [
        {
            "id": ida,
            "kind": "semantic",
            "modality": "text",
            "contents": ["desc a"],
            "vectors": {"text": [0.0] * 1536},
            "metadata": sc,
        },
        {
            "id": idb,
            "kind": "semantic",
            "modality": "text",
            "contents": ["desc b"],
            "vectors": {"text": [0.0] * 1536},
            "metadata": sc,
        },
    ]
    _write_entries(entries)
    # create DESCRIBES edge via /link
    r = _link(ida, idb, "describes", confirm=True)
    assert r.status_code == 200
    nbrs = _diag_neighbors(ida, ["DESCRIBES"])
    assert len(nbrs) > 0, "expected neighbors via DESCRIBES"

