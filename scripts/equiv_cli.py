#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from typing import Any, Dict

import requests


def _print_json(obj: Any) -> None:
    print(json.dumps(obj, ensure_ascii=False, indent=2))


def main() -> None:
    ap = argparse.ArgumentParser(description="Equivalence pending workflow CLI")
    ap.add_argument("action", choices=["list", "add", "confirm", "remove"], help="Action to perform")
    ap.add_argument("--base-url", dest="base_url", default="http://127.0.0.1:8000")
    ap.add_argument("--token", dest="token", default="", help="API token if auth enabled")
    ap.add_argument("--pairs", dest="pairs", default="", help='Pairs JSON: [["src","dst",score?], ...]')
    ap.add_argument("--limit", dest="limit", type=int, default=50)
    ap.add_argument("--weight", dest="weight", type=float, default=None)
    args = ap.parse_args()

    s = requests.Session()
    if args.token:
        s.headers.update({"X-API-Token": args.token})
    base = args.base_url.rstrip("/")

    if args.action == "list":
        r = s.get(f"{base}/equiv/pending", params={"limit": args.limit}, timeout=20)
        r.raise_for_status()
        _print_json(r.json())
        return

    if args.action in ("add", "confirm", "remove"):
        try:
            raw = json.loads(args.pairs) if args.pairs else []
        except Exception:
            raise SystemExit("--pairs must be a JSON list")
        pairs = []
        for item in raw:
            if not item:
                continue
            if len(item) >= 2:
                d: Dict[str, Any] = {"src_id": item[0], "dst_id": item[1]}
                if len(item) >= 3 and isinstance(item[2], (int, float)):
                    d["score"] = float(item[2])
                pairs.append(d)
        body: Dict[str, Any] = {"pairs": pairs}
        if args.action == "confirm" and args.weight is not None:
            body["weight"] = float(args.weight)
        url = {
            "add": f"{base}/equiv/pending/add",
            "confirm": f"{base}/equiv/pending/confirm",
            "remove": f"{base}/equiv/pending/remove",
        }[args.action]
        r = s.post(url, json=body, timeout=30)
        r.raise_for_status()
        _print_json(r.json())


if __name__ == "__main__":
    main()

