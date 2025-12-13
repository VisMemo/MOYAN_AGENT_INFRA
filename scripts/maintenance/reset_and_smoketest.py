#!/usr/bin/env python3
from __future__ import annotations

"""
Reset-and-SmokeTest (online):

Performs an online reset of Qdrant collections and Neo4j graph data (no service stop),
recreates collections via Memory API, then runs a minimal write/search smoke test.

Usage (defaults assume local dev):
  python scripts/maintenance/reset_and_smoketest.py \
      --memory-base http://127.0.0.1:8000 \
      --qdrant-base http://127.0.0.1:6333 \
      --neo4j-uri bolt://127.0.0.1:7687 \
      --neo4j-user neo4j --neo4j-pass password

Env overrides (optional):
  MEMORY_BASE, QDRANT_BASE, NEO4J_URI, NEO4J_USER, NEO4J_PASSWORD
  MEMORY_API_TOKEN, MEMORY_API_TOKEN_HEADER

Notes:
  - If Neo4j HTTP is disabled, HTTP reset will fail; in that case, use cypher-shell:
      cypher-shell -u neo4j -p 'password' "MATCH (n) DETACH DELETE n"
  - Memory API must be running to ensure collections and run smoke tests.
"""

import os
import sys
import time
import subprocess
import argparse
import json
from typing import Any, Dict, Optional, List

import requests


def _env_or(name: str, default: Optional[str] = None) -> Optional[str]:
    v = os.getenv(name)
    if v is None or str(v).strip() == "":
        return default
    return v


def _normalize_neo4j_http(uri: str) -> str:
    # bolt://host:7687 -> http://host:7474
    try:
        from urllib.parse import urlparse
        p = urlparse(uri)
        host = p.hostname or "127.0.0.1"
        # default Neo4j HTTP port is 7474
        return f"http://{host}:7474"
    except Exception:
        return "http://127.0.0.1:7474"


def health_check(memory_base: str) -> bool:
    try:
        r = requests.get(f"{memory_base.rstrip('/')}/health", timeout=3)
        return r.status_code == 200
    except Exception:
        return False


def delete_qdrant_collections(qdrant_base: str, collections: List[str]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"deleted": [], "errors": []}
    for name in collections:
        url = f"{qdrant_base.rstrip('/')}/collections/{name}"
        try:
            resp = requests.delete(url, timeout=5)
            if resp.status_code in (200, 404):
                out["deleted"].append(name)
            else:
                out["errors"].append({"collection": name, "status": resp.status_code, "text": resp.text[:200]})
        except Exception as e:
            out["errors"].append({"collection": name, "error": str(e)})
    return out


def clear_neo4j_http(neo4j_http: str, user: str, pwd: str) -> Dict[str, Any]:
    url = f"{neo4j_http.rstrip('/')}/db/neo4j/tx/commit"
    payload = {"statements": [{"statement": "MATCH (n) DETACH DELETE n"}]}
    try:
        r = requests.post(url, auth=(user, pwd), headers={"Content-Type": "application/json"}, json=payload, timeout=10)
        if r.status_code == 200:
            return {"ok": True}
        return {"ok": False, "status": r.status_code, "text": r.text[:200]}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def ensure_collections(memory_base: str) -> Dict[str, Any]:
    try:
        headers = {
            "X-Tenant-ID": "locomo_bench",
            "X-Request-Signature": "benchmark",
        }
        r = requests.post(f"{memory_base.rstrip('/')}/admin/ensure_collections", headers=headers, timeout=10)
        if r.status_code == 200:
            return r.json() or {"ok": False}
        return {"ok": False, "status": r.status_code, "text": r.text[:200]}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def write_smoke(memory_base: str, *, token: Optional[str] = None, token_header: str = "X-API-Token") -> Dict[str, Any]:
    body = {
        "entries": [
            {
                "kind": "semantic",
                "modality": "text",
                "contents": ["这是一条本地Jina向量的写入验证"],
                "metadata": {
                    "user_id": ["performance_test_user"],
                    "memory_domain": "system_validation",
                    "run_id": f"smoke_{int(time.time())}"
                }
            }
        ]
    }
    headers = {"Content-Type": "application/json"}
    if token:
        headers[token_header or "X-API-Token"] = token
    try:
        r = requests.post(f"{memory_base.rstrip('/')}/write", headers=headers, json=body, timeout=15)
        if r.status_code >= 400:
            return {"ok": False, "status": r.status_code, "text": r.text[:200]}
        return {"ok": True, **(r.json() or {})}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def search_smoke(memory_base: str) -> Dict[str, Any]:
    body = {"query": "验证", "topk": 5, "expand_graph": False}
    try:
        r = requests.post(f"{memory_base.rstrip('/')}/search", headers={"Content-Type": "application/json"}, json=body, timeout=10)
        if r.status_code >= 400:
            return {"ok": False, "status": r.status_code, "text": r.text[:200]}
        data = r.json() or {}
        return {"ok": True, "hits": (data.get("hits") or data.get("results") or [])}
    except Exception as e:
        return {"ok": False, "error": str(e)}


def main() -> None:
    # Hardcoded defaults (no manual input required)
    DEFAULTS = {
        "MEMORY_BASE": "http://127.0.0.1:8000",
        "QDRANT_HOST": "localhost",
        "QDRANT_PORT": "6333",
        "QDRANT_BASE": "http://localhost:6333",
        "NEO4J_URI": "bolt://127.0.0.1:7687",
        "NEO4J_USER": "neo4j",
        "NEO4J_PASSWORD": "zhaoxiang973100",
        "MEMORY_API_TOKEN": "",
        "MEMORY_API_TOKEN_HEADER": "X-API-Token",
    }

    # Allow CLI overrides but default to hardcoded
    ap = argparse.ArgumentParser(description="Online reset Qdrant/Neo4j, ensure collections, and run smoke tests (auto-start Memory API).")
    ap.add_argument("--memory-base", default=DEFAULTS["MEMORY_BASE"])  # e.g., http://127.0.0.1:8000
    ap.add_argument("--qdrant-base", default=DEFAULTS["QDRANT_BASE"])  # e.g., http://localhost:6333
    ap.add_argument("--neo4j-uri", default=DEFAULTS["NEO4J_URI"])      # e.g., bolt://127.0.0.1:7687
    ap.add_argument("--neo4j-user", default=DEFAULTS["NEO4J_USER"])    # e.g., neo4j
    ap.add_argument("--neo4j-pass", default=DEFAULTS["NEO4J_PASSWORD"])# e.g., zhaoxiang973100
    ap.add_argument("--token", default=DEFAULTS["MEMORY_API_TOKEN"])   # optional
    ap.add_argument("--token-header", default=DEFAULTS["MEMORY_API_TOKEN_HEADER"])  # optional
    ap.add_argument("--collections", nargs="*", default=["memory_text", "memory_clip_image", "memory_audio", "memory_face"])
    args = ap.parse_args()

    mem = args.memory_base
    qdr = args.qdrant_base
    neo4j_http = _normalize_neo4j_http(args.neo4j_uri)

    print(f"🔎 Memory API: {mem}")
    print(f"🔎 Qdrant:     {qdr}")
    print(f"🔎 Neo4j HTTP: {neo4j_http}")

    print("\n[1/6] Health check / auto-start Memory API…")
    if not health_check(mem):
        print("⚠️ Memory API 不可达，尝试自动启动…")
        # Try to spawn uvicorn with env overrides so Memory API picks up new backends
        host = "127.0.0.1"; port = 8000
        try:
            from urllib.parse import urlparse
            u = urlparse(mem)
            if u.hostname:
                host = u.hostname
            if u.port:
                port = u.port
        except Exception:
            pass
        env = os.environ.copy()
        env["QDRANT_HOST"] = DEFAULTS["QDRANT_HOST"]
        env["QDRANT_PORT"] = DEFAULTS["QDRANT_PORT"]
        env["NEO4J_URI"] = args.neo4j_uri
        env["NEO4J_USER"] = args.neo4j_user
        env["NEO4J_PASSWORD"] = args.neo4j_pass
        # Optional auth env (noop if not enabled)
        if args.token:
            env["MEMORY_API_TOKEN"] = args.token
            env["MEMORY_API_TOKEN_HEADER"] = args.token_header or "X-API-Token"

        print(f"🔧 启动命令: {sys.executable} -m uvicorn modules.memory.api.server:app --host {host} --port {port}")
        try:
            proc = subprocess.Popen(
                [sys.executable, "-m", "uvicorn", "modules.memory.api.server:app", "--host", host, "--port", str(port)],
                env=env,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                cwd=os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")),
            )
        except Exception as e:
            print(f"❌ 无法启动 Memory API: {e}")
            sys.exit(1)
        # Wait for health
        ok = False
        for _ in range(30):
            time.sleep(1)
            if health_check(mem):
                ok = True
                break
        if not ok:
            print("❌ Memory API 启动失败（健康检查超时）")
            sys.exit(1)
    print("✅ Memory API 可用")

    print("\n[2/6] 删除 Qdrant 旧集合…")
    res_q = delete_qdrant_collections(qdr, args.collections)
    print(json.dumps(res_q, ensure_ascii=False, indent=2))

    print("\n[3/6] 清空 Neo4j 图数据…")
    res_n = clear_neo4j_http(neo4j_http, args.neo4j_user, args.neo4j_pass)
    if not res_n.get("ok"):
        print("⚠️ 清空 Neo4j 失败（可能 REST 端口未开启），请考虑 cypher-shell：MATCH (n) DETACH DELETE n")
        print(json.dumps(res_n, ensure_ascii=False, indent=2))
    else:
        print("✅ Neo4j 图已清空")

    print("\n[4/6] 重建 Qdrant 集合（按 Memory 配置）…")
    res_e = ensure_collections(mem)
    print(json.dumps(res_e, ensure_ascii=False, indent=2))
    if not res_e.get("ok"):
        print("❌ ensure_collections 失败，请检查 Memory API 日志")
        sys.exit(2)

    print("\n[5/6] 写入/搜索冒烟测试…")
    wr = write_smoke(mem, token=args.token, token_header=args.token_header)
    print("写入:", json.dumps(wr, ensure_ascii=False, indent=2))
    sr = search_smoke(mem)
    print("搜索:", json.dumps(sr, ensure_ascii=False, indent=2))
    if not wr.get("ok"):
        print("❌ 写入失败（见上）")
        sys.exit(3)
    if not sr.get("ok"):
        print("❌ 搜索失败（见上）")
        sys.exit(4)
    print("\n[6/6] 完整检查：在线清空 + 重建集合 + 冒烟写入/搜索 全部通过。")


if __name__ == "__main__":
    main()
