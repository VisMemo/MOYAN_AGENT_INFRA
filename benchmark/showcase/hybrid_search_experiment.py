#!/usr/bin/env python3
from __future__ import annotations

"""Local hybrid-search coarse tuning experiment for the Memory showcase pack.

Goal:
- Validate whether native lexical first-stage improves retrieval on the showcase set.
- Run a small coarse hyperparameter sweep against a local Memory service.
- Keep outputs minimal and auditable: one markdown report plus one raw results JSON.
"""

import argparse
import asyncio
import json
import os
import sys
import time
import uuid
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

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
    _get_debug_plan_field,
    _get_usage_field,
    _load_pack,
    _load_queries,
    _poll_job,
    _resolve_api_token_header,
    _score_answer,
    httpx,
)


DEFAULT_BASE_URL = os.getenv("MEMORY_LOCAL_BASE_URL") or "http://127.0.0.1:18080"
DEFAULT_USER_ID = "showcase_user_hybrid_v1"
DEFAULT_MEMORY_DOMAIN = "dialog"
DEFAULT_TOPK = 15

FOCUS_QUERY_IDS: tuple[str, ...] = ("q01", "q02", "q05")
FOCUS_KEYWORDS: Dict[str, tuple[str, ...]] = {
    "q01": ("Aurora",),
    "q02": ("Notion",),
    "q05": ("Flask", "FastAPI"),
}
SMOKE_QUERY_ID = "q05"

SEED_RERANK_WEIGHTS: Dict[str, float] = {
    "alpha_vector": 0.40,
    "beta_bm25": 0.50,
    "gamma_graph": 0.05,
    "delta_recency": 0.05,
}

DEFAULT_LEXICAL_DISABLED_CFG: Dict[str, Any] = {
    "enabled": False,
    "corpus_limit": 500,
    "lexical_topn": 50,
    "normalize_scores": True,
}

SEED_LEXICAL_HYBRID_CFG: Dict[str, Any] = {
    "enabled": True,
    "corpus_limit": 500,
    "lexical_topn": 50,
    "normalize_scores": True,
}


@dataclass(frozen=True)
class ProfileSpec:
    name: str
    rerank_weights: Dict[str, float]
    lexical_hybrid: Dict[str, Any]


COARSE_HYBRID_PROFILES: tuple[ProfileSpec, ...] = (
    ProfileSpec(
        name="hybrid-seed",
        rerank_weights=dict(SEED_RERANK_WEIGHTS),
        lexical_hybrid=dict(SEED_LEXICAL_HYBRID_CFG),
    ),
    ProfileSpec(
        name="bm25-strong",
        rerank_weights={
            "alpha_vector": 0.30,
            "beta_bm25": 0.60,
            "gamma_graph": 0.05,
            "delta_recency": 0.05,
        },
        lexical_hybrid=dict(SEED_LEXICAL_HYBRID_CFG),
    ),
    ProfileSpec(
        name="bm25-mid",
        rerank_weights={
            "alpha_vector": 0.35,
            "beta_bm25": 0.50,
            "gamma_graph": 0.10,
            "delta_recency": 0.05,
        },
        lexical_hybrid=dict(SEED_LEXICAL_HYBRID_CFG),
    ),
    ProfileSpec(
        name="balanced",
        rerank_weights={
            "alpha_vector": 0.40,
            "beta_bm25": 0.40,
            "gamma_graph": 0.15,
            "delta_recency": 0.05,
        },
        lexical_hybrid=dict(SEED_LEXICAL_HYBRID_CFG),
    ),
    ProfileSpec(
        name="vector-mid",
        rerank_weights={
            "alpha_vector": 0.45,
            "beta_bm25": 0.40,
            "gamma_graph": 0.10,
            "delta_recency": 0.05,
        },
        lexical_hybrid=dict(SEED_LEXICAL_HYBRID_CFG),
    ),
    ProfileSpec(
        name="graph-light",
        rerank_weights={
            "alpha_vector": 0.45,
            "beta_bm25": 0.45,
            "gamma_graph": 0.05,
            "delta_recency": 0.05,
        },
        lexical_hybrid=dict(SEED_LEXICAL_HYBRID_CFG),
    ),
    ProfileSpec(
        name="bm25-strong-topn80",
        rerank_weights={
            "alpha_vector": 0.30,
            "beta_bm25": 0.60,
            "gamma_graph": 0.05,
            "delta_recency": 0.05,
        },
        lexical_hybrid={
            "enabled": True,
            "corpus_limit": 500,
            "lexical_topn": 80,
            "normalize_scores": True,
        },
    ),
    ProfileSpec(
        name="bm25-strong-topn30",
        rerank_weights={
            "alpha_vector": 0.30,
            "beta_bm25": 0.60,
            "gamma_graph": 0.05,
            "delta_recency": 0.05,
        },
        lexical_hybrid={
            "enabled": True,
            "corpus_limit": 500,
            "lexical_topn": 30,
            "normalize_scores": True,
        },
    ),
    ProfileSpec(
        name="bm25-strong-corpus800",
        rerank_weights={
            "alpha_vector": 0.30,
            "beta_bm25": 0.60,
            "gamma_graph": 0.05,
            "delta_recency": 0.05,
        },
        lexical_hybrid={
            "enabled": True,
            "corpus_limit": 800,
            "lexical_topn": 50,
            "normalize_scores": True,
        },
    ),
)


@dataclass(frozen=True)
class EvalRow:
    query: QuerySpec
    answer: str
    correct: bool
    retrieval_latency_ms: Optional[float]
    evidence_details: tuple[Dict[str, Any], ...]
    raw_response: Dict[str, Any]
    error: Optional[str] = None


@dataclass(frozen=True)
class ProfileRun:
    name: str
    rerank_weights: Dict[str, float]
    lexical_hybrid: Dict[str, Any]
    rows: tuple[EvalRow, ...]

    @property
    def correct(self) -> int:
        return sum(1 for row in self.rows if row.correct)

    @property
    def total(self) -> int:
        return len(self.rows)

    @property
    def accuracy(self) -> float:
        return (self.correct / self.total) if self.total else 0.0


def _keyword_hit_ratio(run: ProfileRun) -> float:
    total = 0
    hits = 0
    for row in run.rows:
        if row.query.query_id not in FOCUS_QUERY_IDS:
            continue
        total += 1
        if _focus_hits(row, row.query.query_id):
            hits += 1
    return (hits / total) if total else 0.0


def _recommend_profiles(runs: Sequence[ProfileRun], *, limit: int = 3) -> List[ProfileRun]:
    ranked = sorted(
        runs,
        key=lambda run: (
            run.correct,
            _keyword_hit_ratio(run),
            -(_mean_latency_ms(run.rows) or float("inf")),
        ),
        reverse=True,
    )
    return ranked[: max(1, int(limit))]


def _format_weights(weights: Dict[str, float]) -> str:
    return (
        f"a={weights.get('alpha_vector', 0.0):.2f}, "
        f"b={weights.get('beta_bm25', 0.0):.2f}, "
        f"g={weights.get('gamma_graph', 0.0):.2f}, "
        f"d={weights.get('delta_recency', 0.0):.2f}"
    )


def _default_output_dir() -> Path:
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    return DEFAULT_OUTPUT_ROOT / f"hybrid_search_experiment_{ts}"


def _focus_hits(row: EvalRow, query_id: str) -> bool:
    keywords = FOCUS_KEYWORDS.get(query_id) or tuple()
    if not keywords:
        return False
    evidence_blob = "\n".join(str(item.get("text") or "") for item in (row.evidence_details or ()))
    lowered = evidence_blob.lower()
    return all(keyword.lower() in lowered for keyword in keywords)


def _format_evidence(items: Sequence[Dict[str, Any]], *, limit: int = 10) -> List[str]:
    lines: List[str] = []
    for item in items[:limit]:
        text = str(item.get("text") or "").strip()
        if not text:
            continue
        source = str(item.get("source") or "event").strip()
        ts = str(item.get("timestamp") or item.get("timestamp_iso") or "unknown").strip()
        lines.append(f"- [{source}] {ts}: {text}")
    return lines or ["- (no evidence returned)"]


def _mean_latency_ms(rows: Sequence[EvalRow]) -> Optional[float]:
    xs = [float(row.retrieval_latency_ms) for row in rows if row.retrieval_latency_ms is not None and row.error is None]
    if not xs:
        return None
    return sum(xs) / len(xs)


def _serialize_runs(runs: Sequence[ProfileRun]) -> Dict[str, Any]:
    out: Dict[str, Any] = {"profiles": []}
    for run in runs:
        out["profiles"].append(
            {
                "name": run.name,
                "correct": run.correct,
                "total": run.total,
                "accuracy": run.accuracy,
                "mean_retrieval_latency_ms": _mean_latency_ms(run.rows),
                "keyword_hit_ratio": _keyword_hit_ratio(run),
                "rerank_weights": dict(run.rerank_weights),
                "lexical_hybrid": dict(run.lexical_hybrid),
                "queries": [
                    {
                        "query_id": row.query.query_id,
                        "question": row.query.question,
                        "correct": row.correct,
                        "error": row.error,
                        "retrieval_latency_ms": row.retrieval_latency_ms,
                        "keyword_hit": _focus_hits(row, row.query.query_id),
                        "answer": row.answer,
                        "evidence": list(row.evidence_details),
                    }
                    for row in run.rows
                ],
            }
        )
    return out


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
) -> EvalRow:
    body_obj = {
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
            "experiment": "hybrid_search_phase_a",
        },
        "run_id": session_id,
        "topk": int(topk),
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
    name: str,
    http_client: MemoryHttpClient,
    client: httpx.AsyncClient,
    queries: Sequence[QuerySpec],
    user_tokens: Sequence[str],
    session_id: str,
    user_id: str,
    topk: int,
    rerank_weights: Dict[str, float],
    lexical_hybrid: Dict[str, Any],
) -> ProfileRun:
    print(
        f"[profile] {name} | weights=({_format_weights(rerank_weights)}) | "
        f"lexical={json.dumps(lexical_hybrid, ensure_ascii=False)}",
        flush=True,
    )
    await _set_rerank_weights(client=client, http_client=http_client, weights=rerank_weights)
    await _set_lexical_hybrid(client=client, http_client=http_client, cfg=lexical_hybrid)

    rows: List[EvalRow] = []
    total = len(queries)
    for idx, query in enumerate(queries, start=1):
        rows.append(
            await _run_query(
                http_client=http_client,
                client=client,
                query=query,
                user_tokens=user_tokens,
                session_id=session_id,
                user_id=user_id,
                topk=topk,
            )
        )
        print(f"  - query {idx}/{total}: {query.query_id}", flush=True)
    return ProfileRun(
        name=name,
        rerank_weights=dict(rerank_weights),
        lexical_hybrid=dict(lexical_hybrid),
        rows=tuple(rows),
    )


def _render_report(
    *,
    pack: Dict[str, Any],
    base_url: str,
    tenant_id: str,
    user_id: str,
    session_id: str,
    topk: int,
    baseline: ProfileRun,
    hybrids: Sequence[ProfileRun],
) -> str:
    all_runs = [baseline, *hybrids]
    run_by_name = {run.name: run for run in all_runs}
    query_maps = {run.name: {row.query.query_id: row for row in run.rows} for run in all_runs}
    recommended = _recommend_profiles(hybrids, limit=3)
    lines: List[str] = []
    lines.append(f"# Hybrid Search Experiment: {pack.get('pack_id') or 'showcase_pack_v1'}")
    lines.append("")
    lines.append("## Setup")
    lines.append("")
    lines.append(f"- service: `{base_url}`")
    lines.append(f"- tenant_id: `{tenant_id}`")
    lines.append(f"- user_id: `{user_id}`")
    lines.append(f"- session_id: `{session_id}`")
    lines.append(f"- topk: `{topk}`")
    lines.append(f"- baseline profile: `{baseline.name}`")
    lines.append(f"- hybrid profile count: `{len(hybrids)}`")
    lines.append("")

    lines.append("## Overall Ranking")
    lines.append("")
    lines.append("| Rank | Profile | Correct | Accuracy | Focus Hit | Mean Retrieval Latency | Weights | Lexical |")
    lines.append("| ---: | --- | ---: | ---: | ---: | ---: | --- | --- |")
    ranked = sorted(
        all_runs,
        key=lambda run: (
            run.correct,
            _keyword_hit_ratio(run),
            -(_mean_latency_ms(run.rows) or float("inf")),
        ),
        reverse=True,
    )
    for idx, run in enumerate(ranked, start=1):
        latency = _mean_latency_ms(run.rows)
        latency_str = f"{latency:.2f} ms" if latency is not None else "N/A"
        lex = run.lexical_hybrid
        lex_str = "off"
        if bool(lex.get("enabled")):
            lex_str = f"on(topn={lex.get('lexical_topn')}, corpus={lex.get('corpus_limit')})"
        lines.append(
            f"| {idx} | {run.name} | {run.correct}/{run.total} | {run.accuracy:.0%} | "
            f"{_keyword_hit_ratio(run):.0%} | {latency_str} | {_format_weights(run.rerank_weights)} | {lex_str} |"
        )
    lines.append("")

    lines.append("## Recommendation")
    lines.append("")
    if recommended:
        top = recommended[0]
        lines.append(
            f"- 当前粗搜最优 profile 是 `{top.name}`：`{top.correct}/{top.total}`，"
            f"focus 命中率 `{_keyword_hit_ratio(top):.0%}`，平均检索延迟 `{(_mean_latency_ms(top.rows) or 0.0):.2f} ms`。"
        )
        if len(recommended) > 1:
            lines.append("- 候选备选：")
            for run in recommended[1:]:
                lines.append(
                    f"  - `{run.name}`：`{run.correct}/{run.total}`，focus 命中率 `{_keyword_hit_ratio(run):.0%}`"
                )
    lines.append("")

    smoke_rows = {run.name: query_maps[run.name].get(SMOKE_QUERY_ID) for run in all_runs}
    if smoke_rows:
        lines.append("## Smoke Test")
        lines.append("")
        lines.append(
            f"先看 `{SMOKE_QUERY_ID}`，只判断 top evidence 里有没有出现关键词 `{', '.join(FOCUS_KEYWORDS.get(SMOKE_QUERY_ID, ()))}`。"
        )
        lines.append("")
        for run in all_runs:
            row = smoke_rows.get(run.name)
            if not row:
                continue
            lines.append(f"- {run.name}: keyword hit = `{'yes' if _focus_hits(row, SMOKE_QUERY_ID) else 'no'}`")
        lines.append("")

    lines.append("## Focus Queries")
    lines.append("")
    header = "| Query | Expected Keywords | " + " | ".join(run.name for run in all_runs) + " |"
    divider = "| --- | --- | " + " | ".join("---:" for _ in all_runs) + " |"
    lines.append(header)
    lines.append(divider)
    for qid in FOCUS_QUERY_IDS:
        keywords = ", ".join(FOCUS_KEYWORDS.get(qid, ()))
        cells: List[str] = []
        for run in all_runs:
            row = query_maps[run.name].get(qid)
            if not row:
                cells.append("N/A")
                continue
            status = "✓" if row.correct else "✗"
            hit = "kw✓" if _focus_hits(row, qid) else "kw✗"
            cells.append(f"{status} {hit}")
        lines.append(f"| {qid} | {keywords} | " + " | ".join(cells) + " |")
    lines.append("")

    detail_runs = [baseline, *recommended]
    for qid in FOCUS_QUERY_IDS:
        ref_row = query_maps[baseline.name].get(qid)
        if not ref_row:
            continue
        lines.append(f"### {qid} · {ref_row.query.display_title or ref_row.query.question}")
        lines.append("")
        lines.append(f"**Question**: {ref_row.query.question}")
        lines.append(f"**Expected keywords**: {', '.join(FOCUS_KEYWORDS.get(qid, ())) or ref_row.query.gold_answer}")
        lines.append("")
        for run in detail_runs:
            row = query_maps[run.name].get(qid)
            if not row:
                continue
            lines.append(f"**{run.name}**")
            lines.append(f"- correct: `{'yes' if row.correct else 'no'}`")
            lines.append(f"- keyword hit in evidence: `{'yes' if _focus_hits(row, qid) else 'no'}`")
            lines.append(f"- mean retrieval latency: `{(row.retrieval_latency_ms if row.retrieval_latency_ms is not None else 'N/A')}`")
            lines.append(f"- answer: `{row.answer or '(empty)'}`")
            lines.append("- top evidence:")
            lines.extend(_format_evidence(row.evidence_details))
            lines.append("")

    lines.append("## Conclusion")
    lines.append("")
    if recommended:
        top = recommended[0]
        if top.correct > baseline.correct:
            lines.append(
                f"- 最优 hybrid profile `{top.name}` 从 `{baseline.correct}/{baseline.total}` 提升到了 `{top.correct}/{top.total}`。"
            )
        elif top.correct == baseline.correct:
            lines.append(
                f"- 最优 hybrid profile `{top.name}` 与 baseline 都是 `{baseline.correct}/{baseline.total}`，需要继续看 focus evidence 质量和 q01 的答案保守化问题。"
            )
        else:
            lines.append(
                f"- 当前粗搜里最优 hybrid profile `{top.name}` 仍低于 baseline，下一步应优先排查 q01 的 evidence-to-answer 行为。"
            )
    return "\n".join(lines)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Run local hybrid lexical search experiment on the showcase pack.")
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
    parser.add_argument("--poll-timeout-seconds", type=float, default=180.0)
    parser.add_argument("--poll-interval-seconds", type=float, default=1.0)
    parser.add_argument("--timeout-seconds", type=float, default=60.0)
    parser.add_argument("--connect-timeout-seconds", type=float, default=10.0)
    parser.add_argument("--write-timeout-seconds", type=float, default=60.0)
    parser.add_argument("--pool-timeout-seconds", type=float, default=10.0)
    parser.add_argument("--max-hybrid-profiles", type=int, default=0, help="Limit coarse sweep profiles; 0 means all")
    return parser


async def _run(args: argparse.Namespace) -> int:
    pack = _load_pack(Path(args.pack))
    queries = _load_queries(pack)
    turns = _build_turns(pack)

    output_dir = Path(args.output_dir) if args.output_dir else _default_output_dir()
    output_dir.mkdir(parents=True, exist_ok=True)
    report_path = output_dir / "report.md"
    state_path = output_dir / "experiment_state.json"
    results_path = output_dir / "results.json"

    state_data: Dict[str, Any] = {}
    if str(args.state_file or "").strip():
        state_data = json.loads(Path(str(args.state_file)).read_text(encoding="utf-8"))

    tenant_default = "" if bool(args.skip_ingest) else f"exp_showcase_hybrid_{uuid.uuid4().hex[:10]}"
    session_default = "" if bool(args.skip_ingest) else f"showcase_hybrid_{uuid.uuid4().hex[:10]}"
    tenant_id = str(args.tenant_id or state_data.get("tenant_id") or tenant_default)
    user_id = str(args.user_id or state_data.get("user_id") or DEFAULT_USER_ID)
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
        base_before = (((snapshot_before.get("hot_update") or {}).get("base") or {}).get("search") or {})
        effective_before = (((snapshot_before.get("hot_update") or {}).get("effective") or {}).get("search") or {})
        baseline_rerank = dict((base_before.get("rerank") or {}))
        baseline_lexical = dict((base_before.get("lexical_hybrid") or {}))
        original_rerank = dict((effective_before.get("rerank") or {}))
        original_lexical = dict((effective_before.get("lexical_hybrid") or {}))
        baseline_spec = ProfileSpec(
            name="baseline-config",
            rerank_weights=dict(baseline_rerank or SEED_RERANK_WEIGHTS),
            lexical_hybrid=dict(baseline_lexical or DEFAULT_LEXICAL_DISABLED_CFG),
        )
        hybrid_specs = list(COARSE_HYBRID_PROFILES)
        if int(args.max_hybrid_profiles or 0) > 0:
            hybrid_specs = hybrid_specs[: int(args.max_hybrid_profiles)]

        try:
            if bool(args.skip_ingest):
                if not tenant_id or not session_id or not user_id:
                    raise RuntimeError("skip-ingest requires a state file or explicit tenant/session/user values.")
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
                        "experiment": "hybrid_search_phase_a",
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

            baseline = await _run_profile(
                name=baseline_spec.name,
                http_client=http_client,
                client=client,
                queries=queries,
                user_tokens=user_tokens,
                session_id=session_id,
                user_id=user_id,
                topk=int(args.topk),
                rerank_weights=baseline_spec.rerank_weights,
                lexical_hybrid=baseline_spec.lexical_hybrid,
            )
            hybrids: List[ProfileRun] = []
            for spec in hybrid_specs:
                hybrids.append(
                    await _run_profile(
                        name=spec.name,
                        http_client=http_client,
                        client=client,
                        queries=queries,
                        user_tokens=user_tokens,
                        session_id=session_id,
                        user_id=user_id,
                        topk=int(args.topk),
                        rerank_weights=spec.rerank_weights,
                        lexical_hybrid=spec.lexical_hybrid,
                    )
                )
        finally:
            try:
                await _set_rerank_weights(
                    client=client,
                    http_client=http_client,
                    weights=original_rerank or baseline_spec.rerank_weights,
                )
                await _set_lexical_hybrid(
                    client=client,
                    http_client=http_client,
                    cfg=original_lexical or baseline_spec.lexical_hybrid,
                )
            except Exception:
                pass

    results_path.write_text(
        json.dumps(
            {
                "pack_id": str(pack.get("pack_id") or "showcase_pack_v1"),
                "base_url": str(args.base_url),
                "tenant_id": tenant_id,
                "user_id": user_id,
                "session_id": session_id,
                "topk": int(args.topk),
                **_serialize_runs([baseline, *hybrids]),
            },
            ensure_ascii=False,
            indent=2,
        ),
        encoding="utf-8",
    )
    report_path.write_text(
        _render_report(
            pack=pack,
            base_url=str(args.base_url),
            tenant_id=tenant_id,
            user_id=user_id,
            session_id=session_id,
            topk=int(args.topk),
            baseline=baseline,
            hybrids=hybrids,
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
