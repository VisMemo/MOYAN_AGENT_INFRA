from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, MutableMapping, Sequence, Tuple


LONGMEMEVAL_QUESTION_TYPES: Tuple[str, ...] = (
    "single-session-preference",
    "single-session-assistant",
    "temporal-reasoning",
    "multi-session",
    "knowledge-update",
    "single-session-user",
)


@dataclass(frozen=True)
class SubsetMeta:
    dataset: str
    source_path: str
    source_sha256: str
    source_size_bytes: int
    created_at_iso: str
    seed: int
    subset_size: int
    sampling: str
    full_distribution: Dict[str, int]
    subset_distribution: Dict[str, int]


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def distribution(items: Sequence[Mapping[str, Any]], *, key: str = "question_type") -> Dict[str, int]:
    out: Dict[str, int] = {}
    for it in items:
        k = str(it.get(key) or "").strip()
        out[k] = out.get(k, 0) + 1
    return dict(sorted(out.items(), key=lambda kv: (-kv[1], kv[0])))


def _round_robin_adjust(plan: MutableMapping[str, int], *, total: int) -> Dict[str, int]:
    diff = int(total) - int(sum(plan.values()))
    if diff == 0:
        return dict(plan)
    keys = list(plan.keys())
    if not keys:
        raise ValueError("empty plan")
    step = 1 if diff > 0 else -1
    for i in range(abs(diff)):
        plan[keys[i % len(keys)]] = int(plan[keys[i % len(keys)]]) + step
    if sum(plan.values()) != total:
        raise ValueError("failed to adjust plan to total")
    if any(v < 0 for v in plan.values()):
        raise ValueError("plan has negative bucket size after adjust")
    return dict(plan)


def stratified_sample(
    items: Sequence[Mapping[str, Any]],
    *,
    n: int,
    seed: int,
    key: str = "question_type",
    allowed_values: Iterable[str] | None = None,
) -> Tuple[List[Mapping[str, Any]], Dict[str, int]]:
    if n <= 0:
        raise ValueError("n must be > 0")
    if n > len(items):
        raise ValueError(f"n must be <= len(items) (n={n}, len={len(items)})")

    buckets: Dict[str, List[Mapping[str, Any]]] = {}
    for it in items:
        k = str(it.get(key) or "").strip()
        buckets.setdefault(k, []).append(it)

    if allowed_values is not None:
        allowed = {str(x) for x in allowed_values}
        buckets = {k: v for k, v in buckets.items() if k in allowed}
        flat = sum((len(v) for v in buckets.values()), 0)
        if flat != len(items):
            raise ValueError("items contain unknown bucket values; set allowed_values=None or fix inputs")

    total = len(items)
    if total == 0:
        raise ValueError("items must be non-empty")

    plan: Dict[str, int] = {}
    for k, v in buckets.items():
        plan[k] = int(round(n * (len(v) / total)))

    ordered = sorted(buckets.keys(), key=lambda k: (-len(buckets[k]), k))
    plan = {k: plan.get(k, 0) for k in ordered}
    plan = _round_robin_adjust(plan, total=n)

    rng = random.Random(int(seed))
    selected: List[Mapping[str, Any]] = []
    for k in ordered:
        take = int(plan.get(k, 0))
        if take <= 0:
            continue
        if take > len(buckets[k]):
            raise ValueError(f"bucket too small: {k} needs {take} but has {len(buckets[k])}")
        selected.extend(rng.sample(list(buckets[k]), take))

    rng.shuffle(selected)
    if len(selected) != n:
        raise ValueError(f"unexpected selected size: {len(selected)} != {n}")
    return selected, dict(plan)


def build_subset_payload(
    *,
    dataset: str,
    source_path: Path,
    items_full: Sequence[Mapping[str, Any]],
    items_subset: Sequence[Mapping[str, Any]],
    seed: int,
    sampling: str,
) -> Dict[str, Any]:
    src_sha = sha256_file(source_path)
    created = datetime.now(timezone.utc).isoformat()
    meta = SubsetMeta(
        dataset=str(dataset),
        source_path=str(source_path),
        source_sha256=str(src_sha),
        source_size_bytes=int(source_path.stat().st_size),
        created_at_iso=str(created),
        seed=int(seed),
        subset_size=int(len(items_subset)),
        sampling=str(sampling),
        full_distribution=distribution(items_full),
        subset_distribution=distribution(items_subset),
    )
    return {
        "meta": json.loads(json.dumps(meta.__dict__, ensure_ascii=False)),
        "items": [dict(x) for x in items_subset],
    }


def render_subset_report_md(payload: Mapping[str, Any]) -> str:
    meta = payload.get("meta") or {}
    full_dist = meta.get("full_distribution") or {}
    sub_dist = meta.get("subset_distribution") or {}

    lines: List[str] = []
    lines.append("# LongMemEval Subset Report")
    lines.append("")
    lines.append("## Source")
    lines.append(f"- dataset: `{meta.get('dataset')}`")
    lines.append(f"- source_path: `{meta.get('source_path')}`")
    lines.append(f"- source_sha256: `{meta.get('source_sha256')}`")
    lines.append(f"- source_size_bytes: `{meta.get('source_size_bytes')}`")
    lines.append(f"- created_at_iso: `{meta.get('created_at_iso')}`")
    lines.append("")
    lines.append("## Sampling")
    lines.append(f"- sampling: `{meta.get('sampling')}`")
    lines.append(f"- seed: `{meta.get('seed')}`")
    lines.append(f"- subset_size: `{meta.get('subset_size')}`")
    lines.append("")
    lines.append("## Distribution")
    lines.append("")
    lines.append("| question_type | full | subset |")
    lines.append("|---|---:|---:|")
    keys = list(LONGMEMEVAL_QUESTION_TYPES)
    extra = sorted(set(full_dist.keys()) | set(sub_dist.keys()) - set(keys))
    keys.extend(extra)
    for k in keys:
        lines.append(f"| `{k}` | {int(full_dist.get(k, 0))} | {int(sub_dist.get(k, 0))} |")
    lines.append("")
    return "\n".join(lines)


__all__ = [
    "LONGMEMEVAL_QUESTION_TYPES",
    "SubsetMeta",
    "sha256_file",
    "distribution",
    "stratified_sample",
    "build_subset_payload",
    "render_subset_report_md",
]

