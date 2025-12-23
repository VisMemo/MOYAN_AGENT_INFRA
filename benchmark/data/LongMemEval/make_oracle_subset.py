#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, List, Mapping

if __package__ in (None, ""):
    raise SystemExit(
        "Please run as a module from repo root:\n"
        "  python -m benchmark.data.LongMemEval.make_oracle_subset --n 200 --seed 42\n"
    )

from .longmemeval_subset import (
    LONGMEMEVAL_QUESTION_TYPES,
    build_subset_payload,
    render_subset_report_md,
    stratified_sample,
)


def _load_items(path: Path) -> List[Mapping[str, Any]]:
    items = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(items, list):
        raise ValueError(f"expected a JSON list: {path}")
    for i, it in enumerate(items):
        if not isinstance(it, dict):
            raise ValueError(f"item[{i}] is not a dict")
    return items  # type: ignore[return-value]


def _default_out_paths(input_path: Path, *, n: int, seed: int) -> tuple[Path, Path]:
    stem = input_path.name.replace(".json", "")
    out_json = input_path.parent / f"{stem}.subset_{n}_seed{seed}.json"
    out_md = input_path.parent / f"{stem}.subset_{n}_seed{seed}.md"
    return out_json, out_md


def main() -> int:
    ap = argparse.ArgumentParser(description="Create a reproducible 200-question subset for LongMemEval oracle.")
    ap.add_argument(
        "--input",
        type=str,
        default=str(Path(__file__).parent / "longmemeval_oracle.json"),
        help="Path to longmemeval_oracle.json",
    )
    ap.add_argument("--n", type=int, default=200, help="Subset size (default: 200)")
    ap.add_argument("--seed", type=int, default=42, help="Random seed (default: 42)")
    ap.add_argument("--out", type=str, default="", help="Output subset JSON path")
    ap.add_argument("--report", type=str, default="", help="Output report Markdown path")
    args = ap.parse_args()

    input_path = Path(str(args.input)).expanduser().resolve()
    items_full = _load_items(input_path)

    items_subset, plan = stratified_sample(
        items_full,
        n=int(args.n),
        seed=int(args.seed),
        key="question_type",
        allowed_values=LONGMEMEVAL_QUESTION_TYPES,
    )
    sampling = f"stratified(question_type)+rounding(plan={plan})"

    payload: Dict[str, Any] = build_subset_payload(
        dataset="LongMemEval/oracle",
        source_path=input_path,
        items_full=items_full,
        items_subset=items_subset,
        seed=int(args.seed),
        sampling=sampling,
    )

    out_json_default, out_md_default = _default_out_paths(input_path, n=int(args.n), seed=int(args.seed))
    out_json = Path(str(args.out)).expanduser().resolve() if str(args.out).strip() else out_json_default
    out_md = Path(str(args.report)).expanduser().resolve() if str(args.report).strip() else out_md_default

    out_json.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    out_md.write_text(render_subset_report_md(payload), encoding="utf-8")

    meta = payload.get("meta") or {}
    print(f"wrote subset: {out_json}")
    print(f"wrote report: {out_md}")
    print(f"subset_size={meta.get('subset_size')} seed={meta.get('seed')} source_sha256={meta.get('source_sha256')}")
    print(f"subset_distribution={meta.get('subset_distribution')}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
