#!/usr/bin/env python3
from __future__ import annotations

"""Coarse-to-fine optimizer for dialog_v2 retrieval parameters on the showcase pack.

Design goals:
- Always evaluate on a fixed ingest state after the initial ingest.
- Separate service-level knobs (rerank / lexical_hybrid) from request-level dialog_v2 knobs.
- Use a staged search so we do not rely on intuition or a giant brittle grid.
"""

import argparse
import asyncio
import itertools
import json
import os
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

_SHOWCASE_DIR = Path(__file__).resolve().parent
if str(_SHOWCASE_DIR) not in sys.path:
    sys.path.insert(0, str(_SHOWCASE_DIR))

from memory_showcase import (  # type: ignore
    DEFAULT_OUTPUT_ROOT,
    DEFAULT_PACK_PATH,
    MemoryHttpClient,
    QuerySpec,
    _build_turns,
    _derive_retrieval_latency_ms,
    _load_pack,
    _load_queries,
    _poll_job,
    _resolve_api_token_header,
    _score_answer,
    httpx,
)


DEFAULT_BASE_URL = os.getenv("MEMORY_LOCAL_BASE_URL") or "http://127.0.0.1:18080"
DEFAULT_MEMORY_DOMAIN = "dialog"
DEFAULT_TOPK = 15
DEFAULT_CONCURRENCY = 6

FORMAL_BASELINE_RERANK: Dict[str, float] = {
    "alpha_vector": 0.40,
    "beta_bm25": 0.50,
    "gamma_graph": 0.05,
    "delta_recency": 0.05,
}

FORMAL_BASELINE_LEXICAL: Dict[str, Any] = {
    "enabled": False,
    "corpus_limit": 500,
    "lexical_topn": 50,
    "normalize_scores": True,
}

LEXICAL_ON_SEED: Dict[str, Any] = {
    "enabled": True,
    "corpus_limit": 500,
    "lexical_topn": 50,
    "normalize_scores": True,
}

BASE_DIALOG_V2_WEIGHTS: Dict[str, float] = {
    "event_vec": 0.6,
    "vec": 0.6,
    "knowledge": 1.0,
    "entity": 0.3,
    "time": 0.3,
    "recency": 0.35,
    "signal": 0.0,
    "multi": 0.03,
}

BASE_DIALOG_V2_CONTROL: Dict[str, int] = {
    "candidate_k": 50,
    "seed_topn": 15,
    "e_vec_oversample": 3,
    "graph_cap": 5,
    "rrf_k": 90,
}

SERVICE_STAGE_PRESETS: Tuple[Tuple[str, Dict[str, float], Dict[str, Any]], ...] = (
    ("baseline-service", dict(FORMAL_BASELINE_RERANK), dict(FORMAL_BASELINE_LEXICAL)),
    ("lexical-seed", dict(FORMAL_BASELINE_RERANK), dict(LEXICAL_ON_SEED)),
    (
        "bm25-mid",
        {
            "alpha_vector": 0.35,
            "beta_bm25": 0.50,
            "gamma_graph": 0.10,
            "delta_recency": 0.05,
        },
        dict(LEXICAL_ON_SEED),
    ),
    (
        "bm25-strong",
        {
            "alpha_vector": 0.30,
            "beta_bm25": 0.60,
            "gamma_graph": 0.05,
            "delta_recency": 0.05,
        },
        dict(LEXICAL_ON_SEED),
    ),
)

OUTER_COARSE_AXES: Dict[str, Tuple[Any, ...]] = {
    "rrf_k": (90, 60, 40, 25),
    "knowledge": (1.0, 0.80, 0.60, 0.45),
    "multi": (0.03, 0.02, 0.01, 0.005, 0.0),
    "graph_cap": (5, 2, 0),
}

TARGET_QUERY_IDS: Tuple[str, ...] = ("q08", "q11", "q12", "q15")
TARGET_HINTS: Dict[str, Tuple[str, ...]] = {
    "q08": ("钢笔", "明信片"),
    "q11": ("骑车",),
    "q12": ("5 月 22", "下午"),
    "q15": ("周五上午",),
}

FOCUS_QUERY_IDS: Tuple[str, ...] = ("q01", "q02", "q05")
FOCUS_HINTS: Dict[str, Tuple[str, ...]] = {
    "q01": ("Aurora",),
    "q02": ("Notion",),
    "q05": ("Flask", "FastAPI"),
}


@dataclass(frozen=True)
class SearchProfile:
    stage: str
    name: str
    rerank_weights: Dict[str, float]
    lexical_hybrid: Dict[str, Any]
    dialog_v2_weights: Dict[str, float]
    candidate_k: int
    seed_topn: int
    e_vec_oversample: int
    graph_cap: int
    rrf_k: int
    parent: Optional[str] = None
    axis: Optional[str] = None
    axis_value: Optional[Any] = None


@dataclass(frozen=True)
class EvalRow:
    query: QuerySpec
    answer: str
    correct: bool
    retrieval_latency_ms: Optional[float]
    evidence_details: Tuple[Dict[str, Any], ...]
    raw_response: Dict[str, Any]
    error: Optional[str] = None


@dataclass(frozen=True)
class ProfileRun:
    profile: SearchProfile
    rows: Tuple[EvalRow, ...]

    @property
    def correct(self) -> int:
        return sum(1 for row in self.rows if row.correct)

    @property
    def total(self) -> int:
        return len(self.rows)

    @property
    def accuracy(self) -> float:
        return (self.correct / self.total) if self.total else 0.0


def _default_output_dir() -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return DEFAULT_OUTPUT_ROOT / f"dialog_v2_param_optimizer_{ts}"


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Optimize dialog_v2 parameters on a fixed showcase state.")
    parser.add_argument("--base-url", default=DEFAULT_BASE_URL)
    parser.add_argument("--api-token", default="")
    parser.add_argument("--api-token-header", default=None)
    parser.add_argument("--pack", default=str(DEFAULT_PACK_PATH))
    parser.add_argument("--tenant-id", default="")
    parser.add_argument("--user-id", default="")
    parser.add_argument("--session-id", default="")
    parser.add_argument("--output-dir", default="")
    parser.add_argument("--state-file", default="")
    parser.add_argument("--skip-ingest", action="store_true")
    parser.add_argument("--topk", type=int, default=DEFAULT_TOPK)
    parser.add_argument("--concurrency", type=int, default=DEFAULT_CONCURRENCY)
    parser.add_argument("--coarse-top-values", type=int, default=2, help="Per-axis best value count to keep for combo stage.")
    parser.add_argument("--combo-cap", type=int, default=16, help="Maximum coarse combo profiles to evaluate.")
    parser.add_argument("--fine-cap", type=int, default=12, help="Maximum local fine profiles to evaluate.")
    parser.add_argument("--max-service-profiles", type=int, default=0, help="Limit service-stage presets; 0 means all.")
    parser.add_argument("--poll-timeout-seconds", type=float, default=180.0)
    parser.add_argument("--poll-interval-seconds", type=float, default=1.0)
    parser.add_argument("--timeout-seconds", type=float, default=60.0)
    parser.add_argument("--connect-timeout-seconds", type=float, default=10.0)
    parser.add_argument("--write-timeout-seconds", type=float, default=60.0)
    parser.add_argument("--pool-timeout-seconds", type=float, default=10.0)
    return parser


def _hint_hit(items: Sequence[Dict[str, Any]], hints: Sequence[str]) -> bool:
    if not hints:
        return False
    blob = "\n".join(str(item.get("text") or "") for item in items).lower()
    return all(str(h or "").lower() in blob for h in hints)


def _target_correct_count(run: ProfileRun) -> int:
    return sum(1 for row in run.rows if row.query.query_id in TARGET_QUERY_IDS and row.correct)


def _target_hint_count(run: ProfileRun) -> int:
    total = 0
    for row in run.rows:
        hints = TARGET_HINTS.get(row.query.query_id) or tuple()
        if hints and _hint_hit(row.evidence_details, hints):
            total += 1
    return total


def _focus_hint_count(run: ProfileRun) -> int:
    total = 0
    for row in run.rows:
        hints = FOCUS_HINTS.get(row.query.query_id) or tuple()
        if hints and _hint_hit(row.evidence_details, hints):
            total += 1
    return total


def _mean_latency_ms(rows: Sequence[EvalRow]) -> Optional[float]:
    xs = [float(row.retrieval_latency_ms) for row in rows if row.retrieval_latency_ms is not None and row.error is None]
    if not xs:
        return None
    return sum(xs) / len(xs)


def _objective_key(run: ProfileRun) -> Tuple[int, int, int, float]:
    latency = _mean_latency_ms(run.rows)
    latency_penalty = -(latency if latency is not None else float("inf"))
    return (
        run.correct,
        _target_correct_count(run),
        _target_hint_count(run) + _focus_hint_count(run),
        latency_penalty,
    )


def _sort_runs(runs: Sequence[ProfileRun]) -> List[ProfileRun]:
    return sorted(runs, key=_objective_key, reverse=True)


def _format_rerank(weights: Dict[str, float]) -> str:
    return (
        f"a={weights.get('alpha_vector', 0.0):.2f}, "
        f"b={weights.get('beta_bm25', 0.0):.2f}, "
        f"g={weights.get('gamma_graph', 0.0):.2f}, "
        f"d={weights.get('delta_recency', 0.0):.2f}"
    )


def _format_outer(profile: SearchProfile) -> str:
    w = profile.dialog_v2_weights
    return (
        f"rrf={profile.rrf_k}, graph_cap={profile.graph_cap}, "
        f"knowledge={w.get('knowledge', 0.0):.2f}, multi={w.get('multi', 0.0):.3f}, "
        f"signal={w.get('signal', 0.0):.3f}"
    )


def _serialize_profile(profile: SearchProfile) -> Dict[str, Any]:
    return {
        "stage": profile.stage,
        "name": profile.name,
        "parent": profile.parent,
        "axis": profile.axis,
        "axis_value": profile.axis_value,
        "rerank_weights": dict(profile.rerank_weights),
        "lexical_hybrid": dict(profile.lexical_hybrid),
        "dialog_v2_weights": dict(profile.dialog_v2_weights),
        "candidate_k": int(profile.candidate_k),
        "seed_topn": int(profile.seed_topn),
        "e_vec_oversample": int(profile.e_vec_oversample),
        "graph_cap": int(profile.graph_cap),
        "rrf_k": int(profile.rrf_k),
    }


def _serialize_run(run: ProfileRun) -> Dict[str, Any]:
    return {
        "profile": _serialize_profile(run.profile),
        "correct": run.correct,
        "total": run.total,
        "accuracy": run.accuracy,
        "target_correct": _target_correct_count(run),
        "target_hint_count": _target_hint_count(run),
        "focus_hint_count": _focus_hint_count(run),
        "mean_retrieval_latency_ms": _mean_latency_ms(run.rows),
        "queries": [
            {
                "query_id": row.query.query_id,
                "question": row.query.question,
                "correct": row.correct,
                "error": row.error,
                "answer": row.answer,
                "retrieval_latency_ms": row.retrieval_latency_ms,
                "evidence": list(row.evidence_details),
            }
            for row in run.rows
        ],
    }


async def _request_json(
    *,
    client: httpx.AsyncClient,
    http_client: MemoryHttpClient,
    method: str,
    path: str,
    body_obj: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    body = None
    if body_obj is not None:
        body = json.dumps(body_obj, ensure_ascii=False).encode("utf-8")
    response = await client.request(
        method.upper(),
        f"{http_client.base_url.rstrip('/')}{path}",
        content=body,
        headers=http_client._headers(),
    )
    response.raise_for_status()
    return dict(response.json())


async def _get_config_snapshot(*, client: httpx.AsyncClient, http_client: MemoryHttpClient) -> Dict[str, Any]:
    return await _request_json(client=client, http_client=http_client, method="GET", path="/config")


async def _set_rerank_weights(
    *,
    client: httpx.AsyncClient,
    http_client: MemoryHttpClient,
    weights: Dict[str, float],
) -> None:
    await _request_json(
        client=client,
        http_client=http_client,
        method="POST",
        path="/config/search/rerank",
        body_obj=weights,
    )


async def _set_lexical_hybrid(
    *,
    client: httpx.AsyncClient,
    http_client: MemoryHttpClient,
    cfg: Dict[str, Any],
) -> None:
    await _request_json(
        client=client,
        http_client=http_client,
        method="POST",
        path="/config/search/lexical_hybrid",
        body_obj=cfg,
    )


async def _run_query(
    *,
    http_client: MemoryHttpClient,
    client: httpx.AsyncClient,
    query: QuerySpec,
    user_tokens: Sequence[str],
    session_id: str,
    user_id: str,
    topk: int,
    profile: SearchProfile,
) -> EvalRow:
    body_obj: Dict[str, Any] = {
        "query": query.question,
        "user_tokens": list(user_tokens),
        "memory_domain": DEFAULT_MEMORY_DOMAIN,
        "strategy": "dialog_v2",
        "debug": True,
        "with_answer": True,
        "task": str(query.category).upper().replace("-", "_").replace(" ", "_"),
        "llm_policy": "require",
        "backend": "tkg",
        "tkg_explain": True,
        "client_meta": {
            "memory_policy": "user",
            "user_id": user_id,
            "llm_mode": "platform",
            "overwrite_existing": True,
            "experiment": "dialog_v2_param_optimizer",
            "profile": profile.name,
            "stage": profile.stage,
        },
        "run_id": session_id,
        "topk": int(topk),
        "candidate_k": int(profile.candidate_k),
        "seed_topn": int(profile.seed_topn),
        "e_vec_oversample": int(profile.e_vec_oversample),
        "graph_cap": int(profile.graph_cap),
        "rrf_k": int(profile.rrf_k),
        "dialog_v2_weights": dict(profile.dialog_v2_weights),
    }
    try:
        res = await http_client.retrieval(client, body_obj)
        answer = str(res.get("answer") or "").strip()
        score = _score_answer(query, answer)
        return EvalRow(
            query=query,
            answer=answer,
            correct=bool(score.correct),
            retrieval_latency_ms=_derive_retrieval_latency_ms(res),
            evidence_details=tuple(item for item in (res.get("evidence_details") or []) if isinstance(item, dict)),
            raw_response=res,
            error=None,
        )
    except Exception as exc:
        return EvalRow(
            query=query,
            answer="",
            correct=False,
            retrieval_latency_ms=None,
            evidence_details=tuple(),
            raw_response={},
            error=str(exc),
        )


async def _run_profile(
    *,
    http_client: MemoryHttpClient,
    client: httpx.AsyncClient,
    profile: SearchProfile,
    queries: Sequence[QuerySpec],
    user_tokens: Sequence[str],
    session_id: str,
    user_id: str,
    topk: int,
    concurrency: int,
) -> ProfileRun:
    print(
        f"[profile] {profile.stage}/{profile.name} | service=({_format_rerank(profile.rerank_weights)}) "
        f"| lexical={json.dumps(profile.lexical_hybrid, ensure_ascii=False)} | outer=({_format_outer(profile)})",
        flush=True,
    )
    await _set_rerank_weights(client=client, http_client=http_client, weights=profile.rerank_weights)
    await _set_lexical_hybrid(client=client, http_client=http_client, cfg=profile.lexical_hybrid)

    sem = asyncio.Semaphore(max(1, int(concurrency)))

    async def _wrapped(query: QuerySpec) -> EvalRow:
        async with sem:
            row = await _run_query(
                http_client=http_client,
                client=client,
                query=query,
                user_tokens=user_tokens,
                session_id=session_id,
                user_id=user_id,
                topk=topk,
                profile=profile,
            )
            print(f"  - {profile.name}: {query.query_id}", flush=True)
            return row

    rows = await asyncio.gather(*[_wrapped(query) for query in queries])
    return ProfileRun(profile=profile, rows=tuple(rows))


def _build_service_stage_profiles() -> List[SearchProfile]:
    profiles: List[SearchProfile] = []
    for name, rerank, lexical in SERVICE_STAGE_PRESETS:
        profiles.append(
            SearchProfile(
                stage="service",
                name=name,
                rerank_weights=dict(rerank),
                lexical_hybrid=dict(lexical),
                dialog_v2_weights=dict(BASE_DIALOG_V2_WEIGHTS),
                candidate_k=int(BASE_DIALOG_V2_CONTROL["candidate_k"]),
                seed_topn=int(BASE_DIALOG_V2_CONTROL["seed_topn"]),
                e_vec_oversample=int(BASE_DIALOG_V2_CONTROL["e_vec_oversample"]),
                graph_cap=int(BASE_DIALOG_V2_CONTROL["graph_cap"]),
                rrf_k=int(BASE_DIALOG_V2_CONTROL["rrf_k"]),
            )
        )
    return profiles


def _build_axis_sweep_profiles(service_profile: SearchProfile) -> List[SearchProfile]:
    profiles: List[SearchProfile] = [
        SearchProfile(
            stage="outer-axis",
            name="outer-baseline",
            parent=service_profile.name,
            rerank_weights=dict(service_profile.rerank_weights),
            lexical_hybrid=dict(service_profile.lexical_hybrid),
            dialog_v2_weights=dict(BASE_DIALOG_V2_WEIGHTS),
            candidate_k=int(BASE_DIALOG_V2_CONTROL["candidate_k"]),
            seed_topn=int(BASE_DIALOG_V2_CONTROL["seed_topn"]),
            e_vec_oversample=int(BASE_DIALOG_V2_CONTROL["e_vec_oversample"]),
            graph_cap=int(BASE_DIALOG_V2_CONTROL["graph_cap"]),
            rrf_k=int(BASE_DIALOG_V2_CONTROL["rrf_k"]),
        )
    ]

    for value in OUTER_COARSE_AXES["rrf_k"]:
        if int(value) == int(BASE_DIALOG_V2_CONTROL["rrf_k"]):
            continue
        profiles.append(
            SearchProfile(
                stage="outer-axis",
                name=f"axis_rrf_k_{value}",
                parent=service_profile.name,
                axis="rrf_k",
                axis_value=int(value),
                rerank_weights=dict(service_profile.rerank_weights),
                lexical_hybrid=dict(service_profile.lexical_hybrid),
                dialog_v2_weights=dict(BASE_DIALOG_V2_WEIGHTS),
                candidate_k=int(BASE_DIALOG_V2_CONTROL["candidate_k"]),
                seed_topn=int(BASE_DIALOG_V2_CONTROL["seed_topn"]),
                e_vec_oversample=int(BASE_DIALOG_V2_CONTROL["e_vec_oversample"]),
                graph_cap=int(BASE_DIALOG_V2_CONTROL["graph_cap"]),
                rrf_k=int(value),
            )
        )

    for axis in ("knowledge", "multi"):
        for value in OUTER_COARSE_AXES[axis]:
            if float(value) == float(BASE_DIALOG_V2_WEIGHTS[axis]):
                continue
            weights = dict(BASE_DIALOG_V2_WEIGHTS)
            weights[axis] = float(value)
            profiles.append(
                SearchProfile(
                    stage="outer-axis",
                    name=f"axis_{axis}_{str(value).replace('.', '_')}",
                    parent=service_profile.name,
                    axis=axis,
                    axis_value=float(value),
                    rerank_weights=dict(service_profile.rerank_weights),
                    lexical_hybrid=dict(service_profile.lexical_hybrid),
                    dialog_v2_weights=weights,
                    candidate_k=int(BASE_DIALOG_V2_CONTROL["candidate_k"]),
                    seed_topn=int(BASE_DIALOG_V2_CONTROL["seed_topn"]),
                    e_vec_oversample=int(BASE_DIALOG_V2_CONTROL["e_vec_oversample"]),
                    graph_cap=int(BASE_DIALOG_V2_CONTROL["graph_cap"]),
                    rrf_k=int(BASE_DIALOG_V2_CONTROL["rrf_k"]),
                )
            )

    for value in OUTER_COARSE_AXES["graph_cap"]:
        if int(value) == int(BASE_DIALOG_V2_CONTROL["graph_cap"]):
            continue
        profiles.append(
            SearchProfile(
                stage="outer-axis",
                name=f"axis_graph_cap_{value}",
                parent=service_profile.name,
                axis="graph_cap",
                axis_value=int(value),
                rerank_weights=dict(service_profile.rerank_weights),
                lexical_hybrid=dict(service_profile.lexical_hybrid),
                dialog_v2_weights=dict(BASE_DIALOG_V2_WEIGHTS),
                candidate_k=int(BASE_DIALOG_V2_CONTROL["candidate_k"]),
                seed_topn=int(BASE_DIALOG_V2_CONTROL["seed_topn"]),
                e_vec_oversample=int(BASE_DIALOG_V2_CONTROL["e_vec_oversample"]),
                graph_cap=int(value),
                rrf_k=int(BASE_DIALOG_V2_CONTROL["rrf_k"]),
            )
        )
    return profiles


def _pick_top_axis_values(
    axis_runs: Sequence[ProfileRun],
    *,
    coarse_top_values: int,
) -> Dict[str, List[Any]]:
    baseline_values: Dict[str, Any] = {
        "rrf_k": int(BASE_DIALOG_V2_CONTROL["rrf_k"]),
        "knowledge": float(BASE_DIALOG_V2_WEIGHTS["knowledge"]),
        "multi": float(BASE_DIALOG_V2_WEIGHTS["multi"]),
        "graph_cap": int(BASE_DIALOG_V2_CONTROL["graph_cap"]),
    }
    picked: Dict[str, List[Any]] = {key: [] for key in baseline_values}
    grouped: Dict[str, List[ProfileRun]] = {}
    for run in axis_runs:
        axis = str(run.profile.axis or "").strip()
        if axis:
            grouped.setdefault(axis, []).append(run)

    for axis, runs in grouped.items():
        ordered = _sort_runs(runs)
        values: List[Any] = []
        for run in ordered:
            val = run.profile.axis_value
            if val in values:
                continue
            values.append(val)
            if len(values) >= max(1, int(coarse_top_values)):
                break
        if baseline_values[axis] not in values:
            values.append(baseline_values[axis])
        picked[axis] = values
    for axis, baseline_value in baseline_values.items():
        if not picked.get(axis):
            picked[axis] = [baseline_value]
    return picked


def _build_combo_profiles(
    service_profile: SearchProfile,
    *,
    picked_values: Dict[str, List[Any]],
    combo_cap: int,
) -> List[SearchProfile]:
    combos = list(
        itertools.product(
            picked_values["rrf_k"],
            picked_values["knowledge"],
            picked_values["multi"],
            picked_values["graph_cap"],
        )
    )
    profiles: List[SearchProfile] = []
    for idx, (rrf_k, knowledge, multi, graph_cap) in enumerate(combos, start=1):
        weights = dict(BASE_DIALOG_V2_WEIGHTS)
        weights["knowledge"] = float(knowledge)
        weights["multi"] = float(multi)
        profiles.append(
            SearchProfile(
                stage="outer-combo",
                name=f"combo_{idx:02d}",
                parent=service_profile.name,
                rerank_weights=dict(service_profile.rerank_weights),
                lexical_hybrid=dict(service_profile.lexical_hybrid),
                dialog_v2_weights=weights,
                candidate_k=int(BASE_DIALOG_V2_CONTROL["candidate_k"]),
                seed_topn=int(BASE_DIALOG_V2_CONTROL["seed_topn"]),
                e_vec_oversample=int(BASE_DIALOG_V2_CONTROL["e_vec_oversample"]),
                graph_cap=int(graph_cap),
                rrf_k=int(rrf_k),
            )
        )
    baseline_signature = (
        int(BASE_DIALOG_V2_CONTROL["rrf_k"]),
        float(BASE_DIALOG_V2_WEIGHTS["knowledge"]),
        float(BASE_DIALOG_V2_WEIGHTS["multi"]),
        int(BASE_DIALOG_V2_CONTROL["graph_cap"]),
    )
    profiles.sort(
        key=lambda p: (
            0
            if (
                int(p.rrf_k),
                float(p.dialog_v2_weights.get("knowledge", 0.0)),
                float(p.dialog_v2_weights.get("multi", 0.0)),
                int(p.graph_cap),
            )
            == baseline_signature
            else 1
        )
    )
    return profiles[: max(1, int(combo_cap))]


def _neighbor_int(center: int, values: Iterable[int], *, lo: int, hi: int) -> List[int]:
    out = {int(center)}
    for v in values:
        iv = int(v)
        if lo <= iv <= hi:
            out.add(iv)
    return sorted(out)


def _neighbor_float(center: float, values: Iterable[float], *, lo: float, hi: float, digits: int = 3) -> List[float]:
    out = {round(float(center), digits)}
    for v in values:
        fv = round(float(v), digits)
        if lo <= fv <= hi:
            out.add(fv)
    return sorted(out)


def _build_fine_profiles(
    service_profile: SearchProfile,
    *,
    winner: SearchProfile,
    fine_cap: int,
) -> List[SearchProfile]:
    knowledge_center = float(winner.dialog_v2_weights.get("knowledge", BASE_DIALOG_V2_WEIGHTS["knowledge"]))
    multi_center = float(winner.dialog_v2_weights.get("multi", BASE_DIALOG_V2_WEIGHTS["multi"]))
    fine_rrf = _neighbor_int(int(winner.rrf_k), [winner.rrf_k - 15, winner.rrf_k - 10, winner.rrf_k - 5, winner.rrf_k + 5, winner.rrf_k + 10, winner.rrf_k + 15], lo=10, hi=120)
    fine_knowledge = _neighbor_float(knowledge_center, [knowledge_center - 0.15, knowledge_center - 0.10, knowledge_center - 0.05, knowledge_center + 0.05, knowledge_center + 0.10, knowledge_center + 0.15], lo=0.20, hi=1.20)
    fine_multi = _neighbor_float(multi_center, [multi_center - 0.015, multi_center - 0.01, multi_center - 0.005, multi_center + 0.005, multi_center + 0.01, multi_center + 0.015], lo=0.0, hi=0.05)
    fine_graph_cap = _neighbor_int(int(winner.graph_cap), [winner.graph_cap - 2, winner.graph_cap - 1, winner.graph_cap + 1, winner.graph_cap + 2], lo=0, hi=10)

    profiles: List[SearchProfile] = []
    for value in fine_rrf:
        profiles.append(
            SearchProfile(
                stage="outer-fine",
                name=f"fine_rrf_{value}",
                parent=winner.name,
                axis="rrf_k",
                axis_value=int(value),
                rerank_weights=dict(service_profile.rerank_weights),
                lexical_hybrid=dict(service_profile.lexical_hybrid),
                dialog_v2_weights=dict(winner.dialog_v2_weights),
                candidate_k=int(winner.candidate_k),
                seed_topn=int(winner.seed_topn),
                e_vec_oversample=int(winner.e_vec_oversample),
                graph_cap=int(winner.graph_cap),
                rrf_k=int(value),
            )
        )
    for value in fine_knowledge:
        weights = dict(winner.dialog_v2_weights)
        weights["knowledge"] = float(value)
        profiles.append(
            SearchProfile(
                stage="outer-fine",
                name=f"fine_knowledge_{str(value).replace('.', '_')}",
                parent=winner.name,
                axis="knowledge",
                axis_value=float(value),
                rerank_weights=dict(service_profile.rerank_weights),
                lexical_hybrid=dict(service_profile.lexical_hybrid),
                dialog_v2_weights=weights,
                candidate_k=int(winner.candidate_k),
                seed_topn=int(winner.seed_topn),
                e_vec_oversample=int(winner.e_vec_oversample),
                graph_cap=int(winner.graph_cap),
                rrf_k=int(winner.rrf_k),
            )
        )
    for value in fine_multi:
        weights = dict(winner.dialog_v2_weights)
        weights["multi"] = float(value)
        profiles.append(
            SearchProfile(
                stage="outer-fine",
                name=f"fine_multi_{str(value).replace('.', '_')}",
                parent=winner.name,
                axis="multi",
                axis_value=float(value),
                rerank_weights=dict(service_profile.rerank_weights),
                lexical_hybrid=dict(service_profile.lexical_hybrid),
                dialog_v2_weights=weights,
                candidate_k=int(winner.candidate_k),
                seed_topn=int(winner.seed_topn),
                e_vec_oversample=int(winner.e_vec_oversample),
                graph_cap=int(winner.graph_cap),
                rrf_k=int(winner.rrf_k),
            )
        )
    for value in fine_graph_cap:
        profiles.append(
            SearchProfile(
                stage="outer-fine",
                name=f"fine_graph_cap_{value}",
                parent=winner.name,
                axis="graph_cap",
                axis_value=int(value),
                rerank_weights=dict(service_profile.rerank_weights),
                lexical_hybrid=dict(service_profile.lexical_hybrid),
                dialog_v2_weights=dict(winner.dialog_v2_weights),
                candidate_k=int(winner.candidate_k),
                seed_topn=int(winner.seed_topn),
                e_vec_oversample=int(winner.e_vec_oversample),
                graph_cap=int(value),
                rrf_k=int(winner.rrf_k),
            )
        )

    dedup: Dict[Tuple[Any, ...], SearchProfile] = {}
    for profile in profiles:
        key = (
            round(float(profile.dialog_v2_weights.get("knowledge", 0.0)), 3),
            round(float(profile.dialog_v2_weights.get("multi", 0.0)), 3),
            int(profile.graph_cap),
            int(profile.rrf_k),
        )
        dedup.setdefault(key, profile)
    return list(dedup.values())[: max(1, int(fine_cap))]


def _render_stage_table(title: str, runs: Sequence[ProfileRun]) -> List[str]:
    lines = [f"## {title}", "", "| Rank | Profile | Correct | Target Fix | Target Hint | Focus Hint | Mean Retrieval Latency | Outer Params |", "| ---: | --- | ---: | ---: | ---: | ---: | ---: | --- |"]
    for idx, run in enumerate(_sort_runs(runs), start=1):
        latency = _mean_latency_ms(run.rows)
        latency_str = f"{latency:.2f} ms" if latency is not None else "N/A"
        lines.append(
            f"| {idx} | {run.profile.name} | {run.correct}/{run.total} | {_target_correct_count(run)} | "
            f"{_target_hint_count(run)} | {_focus_hint_count(run)} | {latency_str} | {_format_outer(run.profile)} |"
        )
    lines.append("")
    return lines


def _render_report(
    *,
    pack_id: str,
    base_url: str,
    tenant_id: str,
    user_id: str,
    session_id: str,
    topk: int,
    service_runs: Sequence[ProfileRun],
    axis_runs: Sequence[ProfileRun],
    combo_runs: Sequence[ProfileRun],
    fine_runs: Sequence[ProfileRun],
) -> str:
    all_runs = [*service_runs, *axis_runs, *combo_runs, *fine_runs]
    overall = _sort_runs(all_runs)
    best = overall[0] if overall else None
    lines: List[str] = [
        f"# dialog_v2 Parameter Optimization: {pack_id}",
        "",
        "## Setup",
        "",
        f"- service: `{base_url}`",
        f"- tenant_id: `{tenant_id}`",
        f"- user_id: `{user_id}`",
        f"- session_id: `{session_id}`",
        f"- topk: `{topk}`",
        f"- optimization target: answer accuracy first, then target fixes `{', '.join(TARGET_QUERY_IDS)}`",
        "",
    ]
    if best is not None:
        lines.extend(
            [
                "## Winner",
                "",
                f"- best profile: `{best.profile.name}` (`stage={best.profile.stage}`)",
                f"- score: `{best.correct}/{best.total}`",
                f"- target fixes: `{_target_correct_count(best)}` / `{len(TARGET_QUERY_IDS)}`",
                f"- service rerank: `{_format_rerank(best.profile.rerank_weights)}`",
                f"- lexical: `{json.dumps(best.profile.lexical_hybrid, ensure_ascii=False)}`",
                f"- outer: `{_format_outer(best.profile)}`",
                "",
            ]
        )
    lines.extend(_render_stage_table("Stage 0 · Service Presets", service_runs))
    lines.extend(_render_stage_table("Stage 1 · Outer Axis Sweep", axis_runs))
    lines.extend(_render_stage_table("Stage 2 · Outer Combo Sweep", combo_runs))
    lines.extend(_render_stage_table("Stage 3 · Local Fine Sweep", fine_runs))

    lines.append("## Wrong-Set Comparison")
    lines.append("")
    lines.append("| Profile | Wrong Query IDs |")
    lines.append("| --- | --- |")
    for run in overall[: min(8, len(overall))]:
        wrong = [row.query.query_id for row in run.rows if not row.correct]
        lines.append(f"| {run.profile.name} | {', '.join(wrong) or '(none)'} |")
    lines.append("")

    if best is not None:
        lines.append("## Target Query Drilldown")
        lines.append("")
        row_map = {row.query.query_id: row for row in best.rows}
        for qid in TARGET_QUERY_IDS:
            row = row_map.get(qid)
            if row is None:
                continue
            lines.append(f"### {qid} · {row.query.display_title or row.query.question}")
            lines.append("")
            lines.append(f"- correct: `{'yes' if row.correct else 'no'}`")
            lines.append(f"- answer: `{row.answer or '(empty)'}`")
            lines.append(f"- retrieval latency: `{row.retrieval_latency_ms if row.retrieval_latency_ms is not None else 'N/A'}`")
            lines.append("- top evidence:")
            for item in row.evidence_details[:10]:
                text = str(item.get("text") or "").strip()
                if not text:
                    continue
                source = str(item.get("source") or "event")
                ts = str(item.get("timestamp") or item.get("timestamp_iso") or "unknown")
                lines.append(f"  - [{source}] {ts}: {text}")
            lines.append("")
    return "\n".join(lines)


async def _run(args: argparse.Namespace) -> int:
    pack = _load_pack(Path(args.pack))
    queries = _load_queries(pack)
    turns = _build_turns(pack)

    output_dir = Path(args.output_dir) if args.output_dir else _default_output_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "report.md"
    results_path = output_dir / "results.json"
    state_path = output_dir / "experiment_state.json"

    state_data: Dict[str, Any] = {}
    if str(args.state_file or "").strip():
        state_data = json.loads(Path(str(args.state_file)).read_text(encoding="utf-8"))

    tenant_default = "" if bool(args.skip_ingest) else f"opt_showcase_{uuid.uuid4().hex[:10]}"
    user_default = "" if bool(args.skip_ingest) else f"opt_user_{uuid.uuid4().hex[:8]}"
    session_default = "" if bool(args.skip_ingest) else f"opt_session_{uuid.uuid4().hex[:10]}"
    tenant_id = str(args.tenant_id or state_data.get("tenant_id") or tenant_default)
    user_id = str(args.user_id or state_data.get("user_id") or user_default)
    session_id = str(args.session_id or state_data.get("session_id") or session_default)
    user_tokens = [user_id]

    api_token_header = _resolve_api_token_header(args.api_token, args.api_token_header)
    http_client = MemoryHttpClient(
        base_url=str(args.base_url),
        api_token_header=api_token_header,
        api_token=str(args.api_token),
        tenant_id=tenant_id,
    )

    timeout = httpx.Timeout(
        connect=float(args.connect_timeout_seconds),
        read=float(args.timeout_seconds),
        write=float(args.write_timeout_seconds),
        pool=float(args.pool_timeout_seconds),
    )

    async with httpx.AsyncClient(timeout=timeout, trust_env=False) as client:
        snapshot_before = await _get_config_snapshot(client=client, http_client=http_client)
        effective_search = (((snapshot_before.get("hot_update") or {}).get("effective") or {}).get("search") or {})
        original_rerank = dict((effective_search.get("rerank") or {})) or dict(FORMAL_BASELINE_RERANK)
        original_lexical = dict((effective_search.get("lexical_hybrid") or {})) or dict(FORMAL_BASELINE_LEXICAL)

        try:
            if bool(args.skip_ingest):
                if not tenant_id or not session_id or not user_id:
                    raise RuntimeError("skip-ingest requires a state file or explicit tenant/user/session values.")
            else:
                ingest_body = {
                    "session_id": session_id,
                    "commit_id": session_id,
                    "user_tokens": list(user_tokens),
                    "memory_domain": DEFAULT_MEMORY_DOMAIN,
                    "turns": turns,
                    "client_meta": {
                        "memory_policy": "user",
                        "user_id": user_id,
                        "llm_mode": "platform",
                        "overwrite_existing": True,
                        "experiment": "dialog_v2_param_optimizer",
                    },
                    "llm_policy": "require",
                }
                ingest_res = await http_client.ingest_dialog(client, ingest_body)
                job_id = str(ingest_res.get("job_id") or "").strip()
                if not job_id:
                    raise RuntimeError(f"ingest response missing job_id: {ingest_res}")
                final_job = await _poll_job(
                    http_client=http_client,
                    client=client,
                    job_id=job_id,
                    timeout_seconds=float(args.poll_timeout_seconds),
                    poll_interval_seconds=float(args.poll_interval_seconds),
                )
                ingest_status = str(final_job.get("status") or "UNKNOWN")
                if ingest_status != "COMPLETED":
                    raise RuntimeError(f"ingest failed: status={ingest_status} metrics={final_job.get('metrics')}")
                state_path.write_text(
                    json.dumps(
                        {
                            "pack_id": str(pack.get("pack_id") or "showcase_pack_v1"),
                            "tenant_id": tenant_id,
                            "user_id": user_id,
                            "session_id": session_id,
                            "base_url": str(args.base_url),
                        },
                        ensure_ascii=False,
                        indent=2,
                    ),
                    encoding="utf-8",
                )

            service_profiles = _build_service_stage_profiles()
            if int(args.max_service_profiles or 0) > 0:
                service_profiles = service_profiles[: int(args.max_service_profiles)]

            service_runs: List[ProfileRun] = []
            for profile in service_profiles:
                service_runs.append(
                    await _run_profile(
                        http_client=http_client,
                        client=client,
                        profile=profile,
                        queries=queries,
                        user_tokens=user_tokens,
                        session_id=session_id,
                        user_id=user_id,
                        topk=int(args.topk),
                        concurrency=int(args.concurrency),
                    )
                )
            best_service = _sort_runs(service_runs)[0]

            axis_profiles = _build_axis_sweep_profiles(best_service.profile)
            axis_runs: List[ProfileRun] = []
            for profile in axis_profiles:
                axis_runs.append(
                    await _run_profile(
                        http_client=http_client,
                        client=client,
                        profile=profile,
                        queries=queries,
                        user_tokens=user_tokens,
                        session_id=session_id,
                        user_id=user_id,
                        topk=int(args.topk),
                        concurrency=int(args.concurrency),
                    )
                )
            picked_values = _pick_top_axis_values(axis_runs, coarse_top_values=int(args.coarse_top_values))

            combo_profiles = _build_combo_profiles(
                best_service.profile,
                picked_values=picked_values,
                combo_cap=int(args.combo_cap),
            )
            combo_runs: List[ProfileRun] = []
            for profile in combo_profiles:
                combo_runs.append(
                    await _run_profile(
                        http_client=http_client,
                        client=client,
                        profile=profile,
                        queries=queries,
                        user_tokens=user_tokens,
                        session_id=session_id,
                        user_id=user_id,
                        topk=int(args.topk),
                        concurrency=int(args.concurrency),
                    )
                )
            combo_winner = _sort_runs(combo_runs)[0] if combo_runs else _sort_runs(axis_runs)[0]

            fine_profiles = _build_fine_profiles(
                best_service.profile,
                winner=combo_winner.profile,
                fine_cap=int(args.fine_cap),
            )
            fine_runs: List[ProfileRun] = []
            for profile in fine_profiles:
                fine_runs.append(
                    await _run_profile(
                        http_client=http_client,
                        client=client,
                        profile=profile,
                        queries=queries,
                        user_tokens=user_tokens,
                        session_id=session_id,
                        user_id=user_id,
                        topk=int(args.topk),
                        concurrency=int(args.concurrency),
                    )
                )
        finally:
            try:
                await _set_rerank_weights(client=client, http_client=http_client, weights=original_rerank)
                await _set_lexical_hybrid(client=client, http_client=http_client, cfg=original_lexical)
            except Exception:
                pass

    all_runs = [*service_runs, *axis_runs, *combo_runs, *fine_runs]
    overall = _sort_runs(all_runs)
    results_path.write_text(
        json.dumps(
            {
                "pack_id": str(pack.get("pack_id") or "showcase_pack_v1"),
                "base_url": str(args.base_url),
                "tenant_id": tenant_id,
                "user_id": user_id,
                "session_id": session_id,
                "topk": int(args.topk),
                "service_stage": [_serialize_run(run) for run in service_runs],
                "outer_axis_stage": [_serialize_run(run) for run in axis_runs],
                "outer_combo_stage": [_serialize_run(run) for run in combo_runs],
                "outer_fine_stage": [_serialize_run(run) for run in fine_runs],
                "winner": (_serialize_run(overall[0]) if overall else None),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report_path.write_text(
        _render_report(
            pack_id=str(pack.get("pack_id") or "showcase_pack_v1"),
            base_url=str(args.base_url),
            tenant_id=tenant_id,
            user_id=user_id,
            session_id=session_id,
            topk=int(args.topk),
            service_runs=service_runs,
            axis_runs=axis_runs,
            combo_runs=combo_runs,
            fine_runs=fine_runs,
        ),
        encoding="utf-8",
    )
    print(f"-> Report written to: {report_path}")
    print(f"-> Results written to: {results_path}")
    return 0


def main() -> int:
    parser = _build_parser()
    args = parser.parse_args()
    return asyncio.run(_run(args))


if __name__ == "__main__":
    raise SystemExit(main())
