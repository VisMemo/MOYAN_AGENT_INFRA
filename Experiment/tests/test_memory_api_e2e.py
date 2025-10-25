import os
import time
import uuid
import json
from typing import Dict, Any, List

import pytest
import requests


def _load_memorization_cfg() -> Dict[str, Any]:
    try:
        from modules.memorization_agent.application.config import load_memorization_config
        return load_memorization_config()
    except Exception:
        # Fallback: direct YAML load
        import yaml
        p = "modules/memorization_agent/config/memorization.config.yaml"
        if os.path.exists(p):
            with open(p, "r", encoding="utf-8") as f:
                return yaml.safe_load(f) or {}
        return {}


def _get_base_url() -> str:
    # Priority: env → memorization config → default
    env = os.getenv("MEM_API_BASE") or os.getenv("MEMORY_BASE_URL")
    if env:
        return env
    cfg = _load_memorization_cfg()
    try:
        m = cfg.get("memory") or {}
        base = m.get("base_url")
        if base:
            return base
    except Exception:
        pass
    return "http://127.0.0.1:8000"


def _wait_health(base: str, timeout_s: float = 5.0) -> bool:
    t0 = time.time()
    while time.time() - t0 < timeout_s:
        try:
            r = requests.get(f"{base}/health", timeout=1.0)
            if r.status_code == 200:
                return True
        except Exception:
            pass
        time.sleep(0.2)
    return False


def _make_text_entry(text: str, user: str, dom: str, run: str) -> Dict[str, Any]:
    # Provide client-side vectors using local embedder (falls back to hashing if remote not available)
    try:
        from modules.memory.application.config import load_memory_config
        from modules.memory.application.embedding_adapter import build_embedding_from_settings
        cfg = load_memory_config()
        emb = ((cfg.get("memory", {}) or {}).get("vector_store", {}) or {}).get("embedding", {}) or {}
        embed = build_embedding_from_settings(emb)
        vec = embed(text)
        if not isinstance(vec, list) or not vec:
            vec = [0.0] * int(emb.get("dim") or 1536)
    except Exception:
        vec = [0.0] * 1536
    return {
        "kind": "semantic",
        "modality": "text",
        "contents": [text],
        "vectors": {"text": vec},
        "metadata": {"user_id": [user], "memory_domain": dom, "run_id": run},
    }


@pytest.fixture(scope="session")
def api_base() -> str:
    return _get_base_url()


@pytest.fixture(scope="session")
def run_keys() -> Dict[str, str]:
    return {
        "user_id": f"e2e_user_{uuid.uuid4().hex[:6]}",
        "memory_domain": "e2e_domain",
        "run_id": f"e2e_run_{uuid.uuid4().hex[:6]}",
    }


def test_health(api_base: str):
    if not _wait_health(api_base, timeout_s=5.0):
        pytest.skip(f"Memory API not reachable at {api_base}")
    r = requests.get(f"{api_base}/health", timeout=2.0)
    assert r.status_code == 200


def test_ensure_collections(api_base: str):
    if not _wait_health(api_base, timeout_s=5.0):
        pytest.skip(f"Memory API not reachable at {api_base}")
    r = requests.post(f"{api_base}/admin/ensure_collections", timeout=10.0)
    assert r.status_code == 200
    data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
    assert (data or {}).get("ok", True) in (True, None)


def test_write_and_search_small(api_base: str, run_keys: Dict[str, str]):
    if not _wait_health(api_base, timeout_s=5.0):
        pytest.skip(f"Memory API not reachable at {api_base}")

    # Prepare a few entries
    entries: List[Dict[str, Any]] = [
        _make_text_entry("living room", run_keys["user_id"], run_keys["memory_domain"], run_keys["run_id"]),
        _make_text_entry("tv remote", run_keys["user_id"], run_keys["memory_domain"], run_keys["run_id"]),
        _make_text_entry("couch", run_keys["user_id"], run_keys["memory_domain"], run_keys["run_id"]),
    ]
    r = requests.post(f"{api_base}/write", json={"entries": entries, "links": [], "upsert": True}, timeout=120)
    assert r.status_code == 200, f"write failed: {r.status_code} {r.text[:200]}"

    # Search by text
    body = {
        "query": "living room",
        "topk": 5,
        "expand_graph": False,
        "filters": {
            "modality": ["text"],
            "user_id": [run_keys["user_id"]],
            "memory_domain": run_keys["memory_domain"],
            "run_id": run_keys["run_id"],
        },
    }
    r = requests.post(f"{api_base}/search", json=body, timeout=10)
    assert r.status_code == 200
    data = r.json()
    assert isinstance(data.get("hits"), list), f"invalid response: {json.dumps(data)[:200]}"
    # 至少命中一条
    assert len(data["hits"]) >= 1


@pytest.mark.timeout(180)
def test_write_batch_medium(api_base: str, run_keys: Dict[str, str]):
    """验证 /write 在中等批量（~220条）下能按时完成（服务端已分批 upsert）。"""
    if not _wait_health(api_base, timeout_s=5.0):
        pytest.skip(f"Memory API not reachable at {api_base}")

    user = run_keys["user_id"]
    dom = run_keys["memory_domain"]
    run = f"{run_keys['run_id']}_batch"

    entries = [
        _make_text_entry(f"obj_{i}", user, dom, run)
        for i in range(220)
    ]
    t0 = time.time()
    r = requests.post(f"{api_base}/write", json={"entries": entries, "links": [], "upsert": True}, timeout=180)
    elapsed = time.time() - t0
    assert r.status_code == 200, f"write batch failed: {r.status_code} {r.text[:200]}"
    # 经验阈值：220条应在 180s 内完成（qdrant 分批 + neo4j merge）
    assert elapsed < 180, f"/write took too long: {elapsed:.2f}s"

