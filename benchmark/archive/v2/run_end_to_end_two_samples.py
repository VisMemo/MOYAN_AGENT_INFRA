#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests",
#     "neo4j",
# ]
# ///
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import asdict, dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

import requests

# Ensure repo root importable.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
# Also add benchmark and benchmark/scripts for submodule relative imports
BENCHMARK_DIR = ROOT / "benchmark"
BENCHMARK_SCRIPTS_DIR = BENCHMARK_DIR / "scripts"
for p in [str(BENCHMARK_DIR), str(BENCHMARK_SCRIPTS_DIR)]:
    if p not in sys.path:
        sys.path.insert(0, p)

from benchmark.archive.v2.step2_extract_knowledge_tkg_v1 import SYSTEM_PROMPT as TKG_KNOWLEDGE_PROMPT
from benchmark.archive.v2.step2_extract_knowledge_tkg_v1 import parse_knowledge_json as parse_knowledge_json_v2
from benchmark.shared.adapters.base import Query as QueryObj
from benchmark.shared.evaluation.llm_judge import JudgeConfig, LLMJudge
from benchmark.shared.evaluation.metrics import aggregate_metrics
from benchmark.scripts.step1_convert_events import convert_sample
from modules.memory.application.graph_service import GraphService
from modules.memory.application.config import load_memory_config
from modules.memory.contracts.memory_models import Hit, MemoryEntry, SearchFilters, SearchResult
from modules.memory.domain.dialog_tkg_graph_v1 import build_dialog_graph_upsert_v1
from modules.memory.domain.dialog_tkg_vector_index_v1 import build_dialog_tkg_utterance_index_entries_v1
from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.infra.qdrant_store import QdrantStore
from modules.memory.retrieval import retrieval as retrieval_dialog_v1


@dataclass(frozen=True)
class LlmBackendConfig:
    backend: str  # dashscope|openrouter
    model: str
    api_key: str


def _mask(s: str) -> str:
    if not s:
        return ""
    if len(s) <= 6:
        return "*" * len(s)
    return s[:2] + "*" * (len(s) - 6) + s[-4:]


def _load_locomo_samples(path: Path) -> List[Dict[str, Any]]:
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        raise ValueError("locomo input must be a list")
    return data


def _pick_samples(samples: List[Dict[str, Any]], sample_ids: Sequence[str]) -> List[Dict[str, Any]]:
    keep = set(str(x).strip() for x in sample_ids if str(x).strip())
    out = [s for s in samples if str(s.get("sample_id") or "").strip() in keep]
    missing = sorted(list(keep - set(str(s.get("sample_id") or "").strip() for s in out)))
    if missing:
        raise ValueError(f"missing samples: {missing}")
    return out


def _extract_sessions(sample: Dict[str, Any], session_indices: Sequence[int]) -> List[Dict[str, Any]]:
    conv = sample.get("conversation", {})
    turns: List[Dict[str, Any]] = []
    for idx in session_indices:
        key = f"session_{int(idx)}"
        sess = conv.get(key)
        if not isinstance(sess, list):
            continue
        for t in sess:
            if isinstance(t, dict):
                turns.append(dict(t))
    return turns


def _call_llm_json(
    *,
    cfg: LlmBackendConfig,
    system_prompt: str,
    user_prompt: str,
    timeout_s: int = 120,
) -> str:
    if cfg.backend == "dashscope":
        url = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    elif cfg.backend == "openrouter":
        url = "https://openrouter.ai/api/v1/chat/completions"
    else:
        raise ValueError(f"unsupported backend: {cfg.backend}")
    headers = {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"}
    payload = {
        "model": cfg.model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.0,
        "max_tokens": 2048,
        "response_format": {"type": "json_object"},
    }
    resp = requests.post(url, headers=headers, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), timeout=timeout_s)
    resp.raise_for_status()
    data = resp.json()
    return str(data["choices"][0]["message"]["content"])


def _call_llm_text(
    *,
    cfg: LlmBackendConfig,
    system_prompt: str,
    user_prompt: str,
    timeout_s: int = 120,
) -> str:
    if cfg.backend == "dashscope":
        url = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    elif cfg.backend == "openrouter":
        url = "https://openrouter.ai/api/v1/chat/completions"
    else:
        raise ValueError(f"unsupported backend: {cfg.backend}")
    headers = {"Authorization": f"Bearer {cfg.api_key}", "Content-Type": "application/json"}
    payload = {
        "model": cfg.model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "temperature": 0.0,
        "max_tokens": 2048,
    }
    resp = requests.post(url, headers=headers, data=json.dumps(payload, ensure_ascii=False).encode("utf-8"), timeout=timeout_s)
    resp.raise_for_status()
    data = resp.json()
    return str(data["choices"][0]["message"]["content"])


def _extract_api_key_from_run_pipeline_sh(path: Path, env_key: str) -> str:
    """Best-effort parse of benchmark/scripts/run_pipeline.sh for embedded API keys.

    Handles both simple format: export KEY="value"
    And shell default format: export KEY="${KEY:-default_value}"
    """
    try:
        txt = path.read_text(encoding="utf-8")
    except Exception:
        return ""
    # Match patterns like: export DASHSCOPE_API_KEY="..." or export DASHSCOPE_API_KEY="${...:-actual_key}"
    m = re.search(rf'^\s*export\s+{re.escape(env_key)}\s*=\s*["\']([^"\']+)["\']\s*$', txt, flags=re.M)
    if m:
        value = str(m.group(1)).strip()
        # Handle shell default value syntax: ${VAR:-default}
        shell_default = re.match(r'^\$\{[^:]+:-([^}]+)\}$', value)
        if shell_default:
            return str(shell_default.group(1)).strip()
        # If it's a plain value (not a variable reference), return it
        if not value.startswith("$"):
            return value
    return ""


def _resolve_llm_cfg(*, backend: str, model: str, api_key: Optional[str]) -> LlmBackendConfig:
    bk = str(backend).strip().lower()
    if bk not in ("dashscope", "openrouter"):
        raise ValueError("backend must be dashscope|openrouter")
    env_key = "DASHSCOPE_API_KEY" if bk == "dashscope" else "OPENROUTER_API_KEY"
    key = str(api_key or os.environ.get(env_key, "") or "").strip()
    if not key:
        key = _extract_api_key_from_run_pipeline_sh(ROOT / "benchmark/scripts/run_pipeline.sh", env_key)
    if not key:
        raise RuntimeError(f"missing {env_key} (set env or embed in benchmark/scripts/run_pipeline.sh)")
    return LlmBackendConfig(backend=bk, model=str(model), api_key=key)


class _TkgBenchPort:
    """Minimal MemoryPort for V2 benchmark run (TKG-first, no old Memory API).

    - Vector write/search: directly via QdrantStore (memory_text collection), using Locomo user/tenant filters.
    - Graph upsert/explain: directly via GraphService → Neo4jStore (TKG v1.0 schema).
    - Implements only the subset used by retrieval(dialog_v1, backend=\"tkg\").
    """

    def __init__(self, *, vectors: QdrantStore, graph_svc: GraphService):
        self._vectors = vectors
        self._graph_svc = graph_svc

    async def write(
        self,
        entries: List[MemoryEntry],
        links=None,
        *,
        upsert: bool = True,
        return_id_map: bool = False,
    ):
        # Only vector write is needed for this benchmark; links are ignored.
        await self._vectors.upsert_vectors(entries)
        from modules.memory.contracts.memory_models import Version

        return Version(value="v2_bench_qdrant_vectors")

    async def search(
        self,
        query: str,
        *,
        topk: int = 10,
        filters: Optional[SearchFilters] = None,
        expand_graph: bool = True,
        threshold: Optional[float] = None,
        scope: Optional[str] = None,
    ) -> SearchResult:
        fdict = filters.model_dump(exclude_none=True) if isinstance(filters, SearchFilters) else {}
        hits_raw = await self._vectors.search_vectors(query, fdict, int(topk), threshold)
        hits: List[Hit] = []
        for h in hits_raw:
            try:
                entry: MemoryEntry = h["payload"]
                if not isinstance(entry, MemoryEntry):
                    entry = MemoryEntry.model_validate(entry)
                hits.append(Hit(id=str(h.get("id") or ""), score=float(h.get("score") or 0.0), entry=entry))
            except Exception:
                continue
        return SearchResult(hits=hits, neighbors={}, hints="", trace={"graph_backend_used": "tkg", "scope_used": scope})

    async def graph_upsert_v0(self, body) -> None:
        await self._graph_svc.upsert(body)

    async def graph_explain_event_evidence(self, *, tenant_id: str, event_id: str) -> dict:
        return await self._graph_svc.explain_event_evidence(tenant_id=tenant_id, event_id=event_id)


def _facts_raw_from_v2_knowledge(sample_id: str, items: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    facts_raw: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        facts_raw.append(
            {
                "op": "ADD",
                "type": it.get("fact_type") or it.get("type") or "fact",
                "statement": it.get("statement") or "",
                "speaker": it.get("speaker") or "Unknown",
                "importance": it.get("importance") or "medium",
                "status": it.get("status") or "n/a",
                "scope": it.get("scope") or "permanent",
                "source_turn_ids": it.get("source_turn_ids") or [],
                "mentions": it.get("mentions") or [],
                "temporal_grounding": it.get("temporal_grounding") or [],
                "rationale": it.get("rationale"),
                "source_sample_id": sample_id,
            }
        )
    return facts_raw


def _build_dialogue_context_for_prompt(
    *, sample_id: str, sample: Dict[str, Any], session_indices: Sequence[int]
) -> str:
    # Reuse V1 Step2 formatting contract so extractor sees identical context layout.
    conv = sample.get("conversation", {})
    speaker_a = conv.get("speaker_a", "Speaker_A")
    speaker_b = conv.get("speaker_b", "Speaker_B")

    parts: List[str] = []
    parts.append(f"Sample ID: {sample_id}")
    parts.append(f"Speaker A Name: {speaker_a}")
    parts.append(f"Speaker B Name: {speaker_b}")
    parts.append(f"Sessions included: {list(session_indices)}")
    parts.append("\n=== DIALOGUE ===")

    for idx in session_indices:
        key = f"session_{int(idx)}"
        date_time = conv.get(f"{key}_date_time", "")
        # Keep reference time raw (LLM will resolve as instructed by prompt); V1 normalizes but it is optional.
        ref = str(date_time or "").strip()
        parts.append(f"\n[Session {int(idx)}] (Reference Time: {ref})")
        turns = conv.get(key) or []
        if not isinstance(turns, list):
            continue
        for t in turns:
            if not isinstance(t, dict):
                continue
            dia_id = t.get("dia_id", "")
            speaker = t.get("speaker", "")
            text = t.get("text", "")
            if t.get("blip_caption"):
                text = f"{text} [Image: {t['blip_caption']}]"
            parts.append(f"{dia_id} {speaker}: {text}")
    return "\n".join(parts)


def main() -> int:
    for key in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"]:
        os.environ.pop(key, None)

    p = argparse.ArgumentParser(description="Benchmark V2 end-to-end: extract TKG knowledge, upsert graph, run retrieval+judge.")
    p.add_argument("--input", default=str(ROOT / "benchmark/data/locomo/raw/locomo10.json"))
    p.add_argument("--samples", default="conv-26,conv-30")
    p.add_argument("--sessions", default="1")
    p.add_argument("--tenant", default="locomo_bench")
    p.add_argument("--neo4j-uri", default=os.environ.get("NEO4J_URI", "bolt://localhost:7687"))
    p.add_argument("--neo4j-user", default=os.environ.get("NEO4J_USER", "neo4j"))
    p.add_argument("--neo4j-password", default=os.environ.get("NEO4J_PASSWORD", ""))
    p.add_argument("--extract-backend", default="openrouter", choices=["dashscope", "openrouter"])
    p.add_argument("--extract-model", default="google/gemini-2.5-flash")
    p.add_argument("--qa-backend", default="dashscope", choices=["dashscope", "openrouter"])
    p.add_argument("--qa-model", default="qwen-plus")
    p.add_argument("--judge-backend", default="openrouter", choices=["dashscope", "openrouter"])
    p.add_argument("--judge-model", default="google/gemini-2.5-flash-lite")
    p.add_argument("--limit-queries", type=int, default=30)
    p.add_argument("--output-dir", default=str(ROOT / "benchmark/outputs/v2_tkg_experiment"))
    args = p.parse_args()

    sample_ids = [s.strip() for s in str(args.samples or "").split(",") if s.strip()]
    session_indices = [int(x) for x in str(args.sessions or "1").split(",") if str(x).strip().isdigit()] or [1]
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    if not str(args.neo4j_password or "").strip():
        raise RuntimeError("NEO4J_PASSWORD is required (set env or pass --neo4j-password)")

    extract_cfg = _resolve_llm_cfg(backend=str(args.extract_backend), model=str(args.extract_model), api_key=None)
    qa_cfg = _resolve_llm_cfg(backend=str(args.qa_backend), model=str(args.qa_model), api_key=None)
    judge_cfg = _resolve_llm_cfg(backend=str(args.judge_backend), model=str(args.judge_model), api_key=None)
    print(f"Extract backend={extract_cfg.backend} model={extract_cfg.model} key={_mask(extract_cfg.api_key)}")
    print(f"QA backend={qa_cfg.backend} model={qa_cfg.model} key={_mask(qa_cfg.api_key)}")
    print(f"Judge backend={judge_cfg.backend} model={judge_cfg.model} key={_mask(judge_cfg.api_key)}")

    # Load shared memory config for vector + graph backends (reuse production settings).
    cfg = load_memory_config()
    vec_settings = dict(((cfg.get("memory") or {}).get("vector_store") or {}))
    graph_settings = dict(((cfg.get("memory") or {}).get("graph_store") or {}))

    # Override Neo4j connection from CLI/env if provided.
    graph_settings.setdefault("uri", str(args.neo4j_uri))
    graph_settings.setdefault("user", str(args.neo4j_user))
    graph_settings.setdefault("password", str(args.neo4j_password))

    # Graph backend (Neo4j, TKG v1.0 schema)
    neo = Neo4jStore(settings=graph_settings)
    graph_svc = GraphService(neo)

    # Vector backend (Qdrant text collection for utterance index)
    vec = QdrantStore(settings=vec_settings)
    port = _TkgBenchPort(vectors=vec, graph_svc=graph_svc)

    # Judge (soft J-score)
    judge = LLMJudge(JudgeConfig(backend=judge_cfg.backend, model=judge_cfg.model, api_key=judge_cfg.api_key, temperature=0.0))

    samples = _pick_samples(_load_locomo_samples(Path(args.input)), sample_ids)

    all_records: List[Dict[str, Any]] = []
    for sample in samples:
        sample_id = str(sample.get("sample_id") or "").strip()
        if not sample_id:
            continue

        # Build Step1 events+queries (for queries list + stable dia_id/speaker fields)
        events, queries = convert_sample(sample, tenant_id=str(args.tenant), user_id_prefix="locomo_user")
        # Use only queries within this sample; limit for quick experiment
        queries = list(queries)[: max(1, int(args.limit_queries))]

        # Build turns for selected sessions
        turns = _extract_sessions(sample, session_indices)

        # Step2 (V2): extract TKG Knowledge items via LLM
        ctx = _build_dialogue_context_for_prompt(sample_id=sample_id, sample=sample, session_indices=session_indices)
        raw = _call_llm_json(cfg=extract_cfg, system_prompt=TKG_KNOWLEDGE_PROMPT, user_prompt=ctx, timeout_s=180)
        knowledge_items = parse_knowledge_json_v2(raw)
        (out_dir / f"{sample_id}.knowledge.json").write_text(json.dumps(knowledge_items, ensure_ascii=False, indent=2), encoding="utf-8")

        # Step3: build graph upsert + utterance index entries
        facts_raw = _facts_raw_from_v2_knowledge(sample_id, knowledge_items)
        user_token = f"locomo_user_{sample_id}"
        graph_build = build_dialog_graph_upsert_v1(
            tenant_id=str(args.tenant),
            session_id=str(sample_id),
            user_tokens=[user_token],
            turns=turns,
            memory_domain="dialog",
            facts_raw=facts_raw,
            reference_time_iso=None,
            turn_interval_seconds=60,
            source_id=f"locomo::{sample_id}",
        )
        awaitable = port.graph_upsert_v0(graph_build.request)
        import asyncio
        asyncio.run(awaitable)

        idx = build_dialog_tkg_utterance_index_entries_v1(
            tenant_id=str(args.tenant),
            session_id=str(sample_id),
            user_tokens=[user_token],
            memory_domain="dialog",
            turns=turns,
            graph_build=graph_build,
        )
        asyncio.run(port.write(idx.entries))

        # Step5: retrieval + QA + Judge
        for q in queries:
            qtext = str(q.get("text") or "")
            qid = str(q.get("query_id") or "")
            task = str(q.get("task") or "L1")
            gold = str(q.get("ground_truth") or "")
            evidence_ids = list(q.get("evidence_ids") or [])

            ans = asyncio.run(
                retrieval_dialog_v1(
                    port,
                    tenant_id=str(args.tenant),
                    user_tokens=[user_token],
                    query=qtext,
                    strategy="dialog_v1",
                    topk=30,
                    memory_domain="dialog",
                    user_match="all",
                    debug=True,
                    with_answer=True,
                    task=task,
                    llm_policy="best_effort",
                    qa_generate=lambda sp, up: _call_llm_text(cfg=qa_cfg, system_prompt=sp, user_prompt=up, timeout_s=180),
                    backend="tkg",
                    tkg_explain=True,
                    tkg_explain_topn=5,
                )
            )
            answer_text = str(ans.get("answer") or "")
            # 使用二元 CORRECT/WRONG 评价（LoCoMo Backboard 风格）
            binary_result = judge.evaluate_binary(
                question=qtext,
                generated_answer=answer_text,
                gold_answer=gold,
            )
            rec = {
                "sample_id": sample_id,
                "query_id": qid,
                "task": task,
                "question": qtext,
                "ground_truth": gold,
                "gold_evidence_ids": evidence_ids,
                "answer": answer_text,
                "j_score": {
                    "binary_label": binary_result.label,
                    "binary_correct": binary_result.score,
                    "reasoning": binary_result.reasoning,
                },
                "debug": ans.get("debug"),
            }
            all_records.append(rec)
            print(f"{sample_id} {qid} correct={binary_result.label} ({binary_result.score}) evidence={len(list(ans.get('evidence') or []))}")

    out_path = out_dir / "results.jsonl"
    with out_path.open("w", encoding="utf-8") as f:
        for r in all_records:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    # 聚合：计算 accuracy = mean(binary_correct)
    binary_scores = [r["j_score"]["binary_correct"] for r in all_records if isinstance(r.get("j_score"), dict)]
    accuracy = sum(binary_scores) / len(binary_scores) if binary_scores else 0.0
    agg = {"accuracy": round(accuracy, 4), "total": len(binary_scores), "correct": int(sum(binary_scores))}
    (out_dir / "aggregate.json").write_text(json.dumps(agg, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(agg, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
