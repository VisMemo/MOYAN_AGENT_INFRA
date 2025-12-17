from __future__ import annotations

import argparse
import asyncio
import json
import os
import time
from typing import Any, Dict, List, Mapping, Optional

import httpx


def _headers_for_tenant(tenant_id: str) -> Dict[str, str]:
    tenant = (tenant_id or "").strip() or "default"
    return {"X-Tenant-ID": tenant}


def _build_filters(
    *,
    tenant_id: str,
    user_ids: List[str],
    memory_domain: Optional[str],
    run_id: Optional[str],
    user_match: str,
) -> Dict[str, Any]:
    filters: Dict[str, Any] = {"tenant_id": tenant_id, "user_id": list(user_ids), "user_match": user_match}
    if memory_domain:
        filters["memory_domain"] = str(memory_domain)
    if run_id:
        filters["run_id"] = str(run_id)
    return filters


async def _poll_ingest(
    mema: httpx.AsyncClient,
    *,
    task_id: str,
    timeout_s: float,
    poll_interval_s: float,
) -> Dict[str, Any]:
    deadline = time.time() + max(1.0, float(timeout_s))
    last: Dict[str, Any] = {}
    while time.time() < deadline:
        r = await mema.get(f"/ingest/{task_id}")
        r.raise_for_status()
        last = r.json()
        status = str(last.get("status") or "")
        if status in {"succeeded", "failed"}:
            return last
        await asyncio.sleep(max(0.01, float(poll_interval_s)))
    raise TimeoutError(f"ingest_poll_timeout task_id={task_id} last_status={last.get('status')}")


async def run_pipeline_demo(
    *,
    mema: httpx.AsyncClient,
    memory: httpx.AsyncClient,
    video_path: str,
    tenant_id: str,
    user_ids: List[str],
    memory_domain: str,
    run_id: Optional[str],
    query: str,
    user_match: str = "all",
    ingest_timeout_s: float = 300.0,
    poll_interval_s: float = 0.2,
    topk: int = 10,
) -> Dict[str, Any]:
    if not os.path.exists(video_path):
        raise FileNotFoundError(video_path)

    ingest_payload: Dict[str, Any] = {
        "path": video_path,
        "tenant_id": tenant_id,
        "user_ids": list(user_ids),
        "memory_domain": memory_domain,
    }
    if run_id:
        ingest_payload["run_id"] = run_id

    ingest_resp = await mema.post("/ingest", json=ingest_payload)
    ingest_resp.raise_for_status()
    task_id = str(ingest_resp.json().get("task_id"))
    status = await _poll_ingest(mema, task_id=task_id, timeout_s=ingest_timeout_s, poll_interval_s=poll_interval_s)
    if str(status.get("status")) != "succeeded":
        return {"ok": False, "task": status, "search": None, "timeline": None, "places": None}

    routing_ctx = status.get("routing_ctx") if isinstance(status.get("routing_ctx"), dict) else {}
    resolved_run_id = str(routing_ctx.get("run_id") or task_id)
    resolved_domain = str(routing_ctx.get("memory_domain") or memory_domain)
    resolved_users = routing_ctx.get("user_id") if isinstance(routing_ctx.get("user_id"), list) else list(user_ids)

    filters = _build_filters(
        tenant_id=str(tenant_id or "default"),
        user_ids=[str(u) for u in resolved_users],
        memory_domain=resolved_domain,
        run_id=resolved_run_id,
        user_match=user_match,
    )
    headers = _headers_for_tenant(str(tenant_id or "default"))

    search_body = {"query": query, "topk": int(topk), "expand_graph": True, "filters": filters}
    search_resp = await memory.post("/search", headers=headers, json=search_body)
    search_resp.raise_for_status()

    timeline_body = {"query": query, "filters": filters, "granularity": "clip", "max_segments": 50}
    timeline_resp = await memory.post("/timeline_summary", headers=headers, json=timeline_body)
    timeline_resp.raise_for_status()

    places_resp = await memory.get("/graph/v0/places", headers=headers, params={"limit": 20})
    places_resp.raise_for_status()

    return {
        "ok": True,
        "task": status,
        "search": search_resp.json(),
        "timeline": timeline_resp.json(),
        "places": places_resp.json(),
        "resolved": {
            "tenant_id": str(tenant_id or "default"),
            "user_ids": [str(u) for u in resolved_users],
            "memory_domain": resolved_domain,
            "run_id": resolved_run_id,
        },
    }


def _parse_args(argv: Optional[List[str]] = None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description="Graph Building Pipeline Demo (ingest via mema, search via memory).")
    p.add_argument("--mema-url", default="http://127.0.0.1:8081", help="Memorization Agent ops server base URL")
    p.add_argument("--memory-url", default="http://127.0.0.1:8000", help="Memory service base URL")
    p.add_argument("--video", required=True, help="Path to a local video file (must exist)")
    p.add_argument("--tenant-id", default="default")
    p.add_argument("--user-id", action="append", dest="user_ids", default=[], help="Repeatable user token, e.g. u:alice")
    p.add_argument("--memory-domain", default="video")
    p.add_argument("--run-id", default=None)
    p.add_argument("--query", default="What happened in this video?")
    p.add_argument("--topk", type=int, default=10)
    p.add_argument("--timeout-s", type=float, default=300.0)
    return p.parse_args(argv)


async def _amain(args: argparse.Namespace) -> int:
    user_ids = list(args.user_ids or [])
    if not user_ids:
        user_ids = ["u:demo"]
    async with httpx.AsyncClient(base_url=str(args.mema_url).rstrip("/"), timeout=60.0, trust_env=False) as mema:
        async with httpx.AsyncClient(base_url=str(args.memory_url).rstrip("/"), timeout=60.0, trust_env=False) as memory:
            out = await run_pipeline_demo(
                mema=mema,
                memory=memory,
                video_path=str(args.video),
                tenant_id=str(args.tenant_id),
                user_ids=[str(u) for u in user_ids],
                memory_domain=str(args.memory_domain),
                run_id=str(args.run_id) if args.run_id else None,
                query=str(args.query),
                topk=int(args.topk),
                ingest_timeout_s=float(args.timeout_s),
            )
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0 if out.get("ok") else 2


def main() -> None:
    args = _parse_args()
    raise SystemExit(asyncio.run(_amain(args)))


if __name__ == "__main__":
    main()

