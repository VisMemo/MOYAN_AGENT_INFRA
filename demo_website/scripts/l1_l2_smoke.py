#!/usr/bin/env python3
from __future__ import annotations

import json
import os
import sys
import urllib.parse
import urllib.request


def _env(name: str, default: str) -> str:
    return os.getenv(name, default).strip()


def _request_json(url: str, *, headers: dict[str, str], body: dict | None = None) -> dict:
    data = None
    if body is not None:
        data = json.dumps(body).encode("utf-8")
        headers = {**headers, "Content-Type": "application/json"}
    req = urllib.request.Request(url, headers=headers, data=data, method="POST" if data else "GET")
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    api_base = _env("DEMO_API_BASE", "http://127.0.0.1:8000").rstrip("/")
    tenant_id = _env("DEMO_TENANT_ID", "test_tenant")
    run_id = _env("DEMO_RUN_ID", "Jian.mp4")
    user_id = _env("DEMO_USER_ID", "subject_1")
    memory_domain = _env("DEMO_MEMORY_DOMAIN", "general")
    token = _env("MEMORY_API_TOKEN", "") or _env("MEMA_MEMORY_TOKEN", "")

    headers = {"X-Tenant-ID": tenant_id}
    if token:
        headers["X-API-Token"] = token

    failures = 0

    try:
        params = urllib.parse.urlencode({"source_id": run_id, "limit": 5})
        events = _request_json(f"{api_base}/graph/v0/events?{params}", headers=headers)
        items = events.get("items") if isinstance(events, dict) else events
        if not isinstance(items, list):
            print("FAIL graph events: unexpected response shape")
            failures += 1
        elif items:
            evt = items[0]
            if "event_type" not in evt or "action" not in evt:
                print("WARN graph events: event_type/action missing in response")
            if "relations" not in evt:
                print("WARN graph events: relations missing in response")
        else:
            print("WARN graph events: empty items")
    except Exception as exc:
        print(f"FAIL graph events: {exc}")
        failures += 1

    try:
        body = {
            "keywords": ["AI", "artificial intelligence"],
            "topk": 5,
            "filters": {
                "tenant_id": tenant_id,
                "run_id": run_id,
                "user_id": [user_id],
                "memory_domain": memory_domain,
            },
        }
        res = _request_json(f"{api_base}/speech_search", headers=headers, body=body)
        utterances = res.get("utterances", []) if isinstance(res, dict) else []
        if not isinstance(utterances, list):
            print("FAIL speech_search: unexpected response shape")
            failures += 1
        elif not utterances:
            print("WARN speech_search: no hits")
    except Exception as exc:
        print(f"FAIL speech_search: {exc}")
        failures += 1

    try:
        body = {
            "objects": ["cup"],
            "query": "red",
            "topk": 5,
            "filters": {
                "tenant_id": tenant_id,
                "run_id": run_id,
                "user_id": [user_id],
                "memory_domain": memory_domain,
            },
        }
        res = _request_json(f"{api_base}/object_search", headers=headers, body=body)
        if not isinstance(res, dict) or "items" not in res:
            print("FAIL object_search: unexpected response shape")
            failures += 1
        elif not res.get("items"):
            print("WARN object_search: no hits")
    except Exception as exc:
        print(f"FAIL object_search: {exc}")
        failures += 1

    if failures:
        print(f"SMOKE FAILED ({failures})")
        return 1
    print("SMOKE OK")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
