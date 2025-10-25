from __future__ import annotations

"""
确认 equivalence 候选的小工具：

用法示例：
  PYTHONPATH=MOYAN_Agent_Infra:. python3 MOYAN_Agent_Infra/modules/memorization_agent/scripts/confirm_equivalence.py \
      --from-summary /path/to/summary.json --mode http --base-url http://127.0.0.1:8000

或指定单对：
  PYTHONPATH=MOYAN_Agent_Infra:. python3 .../confirm_equivalence.py --pair src_id dst_id --mode local
"""

import argparse
import json
from typing import List, Tuple

from modules.memorization_agent.adapters.memory_adapter import MemoryAdapter


def _load_pairs_from_summary(path: str) -> List[Tuple[str, str]]:
    with open(path, "r", encoding="utf-8") as f:
        data = json.load(f) or {}
    pairs = []
    for item in data.get("equivalence_pending", []) or []:
        src = item.get("src")
        dst = item.get("dst")
        if src and dst:
            pairs.append((src, dst))
    return pairs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-summary", help="Path to summary.json containing equivalence_pending list")
    ap.add_argument("--pair", nargs=2, action="append", help="Confirm a single pair: src_id dst_id (can repeat)")
    ap.add_argument("--mode", default="local", choices=["local", "http"], help="MemoryAdapter mode")
    ap.add_argument("--base-url", default=None, help="Memory API base url when mode=http")
    args = ap.parse_args()

    pairs: List[Tuple[str, str]] = []
    if args.from_summary:
        pairs.extend(_load_pairs_from_summary(args.from_summary))
    if args.pair:
        for src, dst in args.pair:
            pairs.append((src, dst))

    if not pairs:
        print("No pairs found to confirm.")
        return

    adapter = MemoryAdapter(mode=args.mode, base_url=args.base_url)
    ok = 0
    errors = []
    import anyio

    async def _run():
        nonlocal ok, errors
        for src, dst in pairs:
            try:
                resp = await adapter.link(src, dst, "equivalence", confirm=True)
                if resp.get("ok"):
                    ok += 1
                else:
                    errors.append({"src": src, "dst": dst, "error": resp.get("error")})
            except Exception as e:
                errors.append({"src": src, "dst": dst, "error": str(e)})

    anyio.run(_run)
    print(f"Confirmed: {ok}/{len(pairs)}")
    if errors:
        print("Errors:", json.dumps(errors, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

