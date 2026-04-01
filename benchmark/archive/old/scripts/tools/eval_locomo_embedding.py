#!/usr/bin/env python3
"""Quick sanity check of text embedding quality on LoCoMo-10.

Usage (from repo root):

  python -m benchmark.scripts.tools.eval_locomo_embedding \
    --samples 50 --neg-per-query 10

This loads ``locomo10.json``, pairs each question with its annotated evidence
turns, embeds both via the current memory embedding provider, and reports the
cosine similarity distribution for positive (q, evidence) pairs versus
randomly sampled negative turns.
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Sequence

from modules.memory.application.embedding_adapter import build_embedding_from_settings

try:
    from openai import OpenAI  # type: ignore
except Exception:  # pragma: no cover - optional dependency
    OpenAI = None  # type: ignore[assignment]

try:
    from yaml import safe_load  # type: ignore
except Exception:  # pragma: no cover - best-effort optional dep
    safe_load = None  # type: ignore[assignment]


REPO_ROOT = Path(__file__).resolve().parents[3]
LOCOMO_PATH = REPO_ROOT / "benchmark/datasets/raw/locomo/dataset/locomo10.json"
MEMORY_CONFIG_PATH = REPO_ROOT / "modules/memory/config/memory.config.yaml"


@dataclass
class QAPair:
    question: str
    evidence_ids: List[str]
    category: int | None = None


def load_locomo_dataset(path: Path) -> tuple[List[QAPair], Dict[str, str]]:
    with path.open("r", encoding="utf-8") as f:
        data = json.load(f)

    id_to_text: Dict[str, str] = {}
    for block in data:
        conv = block.get("conversation")
        if not isinstance(conv, dict):
            continue
        for key, value in conv.items():
            if not key.startswith("session_"):
                continue
            if not isinstance(value, list):
                continue
            for turn in value:
                did = turn.get("dia_id")
                text = turn.get("text")
                if did and isinstance(text, str) and text.strip():
                    id_to_text[did] = text.strip()

    qa_pairs: List[QAPair] = []
    for block in data:
        for qa in block.get("qa", []):
            q = qa.get("question")
            ev_ids = [eid for eid in qa.get("evidence", []) if eid in id_to_text]
            if not isinstance(q, str) or not q.strip() or not ev_ids:
                continue
            qa_pairs.append(
                QAPair(question=q.strip(), evidence_ids=list(ev_ids), category=qa.get("category"))
            )

    return qa_pairs, id_to_text


def load_embedding_settings() -> Optional[Dict[str, object]]:
    if safe_load is None or not MEMORY_CONFIG_PATH.exists():
        return None
    try:
        with MEMORY_CONFIG_PATH.open("r", encoding="utf-8") as f:
            cfg = safe_load(f) or {}
    except Exception:
        return None
    mem = cfg.get("memory") if isinstance(cfg, dict) else None
    vs = mem.get("vector_store") if isinstance(mem, dict) else None
    emb = vs.get("embedding") if isinstance(vs, dict) else None
    return emb if isinstance(emb, dict) else None


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    if not a or not b or len(a) != len(b):
        return 0.0
    dot = 0.0
    na = 0.0
    nb = 0.0
    for x, y in zip(a, b):
        fx = float(x)
        fy = float(y)
        dot += fx * fy
        na += fx * fx
        nb += fy * fy
    if na <= 0.0 or nb <= 0.0:
        return 0.0
    return dot / (math.sqrt(na) * math.sqrt(nb))


def summarize(values: Iterable[float]) -> dict:
    vals = [float(v) for v in values if not math.isnan(float(v))]
    if not vals:
        return {"count": 0}
    vals.sort()
    n = len(vals)
    mean = sum(vals) / n

    def _pct(p: float) -> float:
        if n == 0:
            return 0.0
        idx = min(max(int(p * n), 0), n - 1)
        return vals[idx]

    return {
        "count": n,
        "mean": mean,
        "min": vals[0],
        "p25": _pct(0.25),
        "p50": _pct(0.50),
        "p75": _pct(0.75),
        "p90": _pct(0.90),
        "p95": _pct(0.95),
        "max": vals[-1],
        ">0.2": sum(1 for v in vals if v > 0.2) / n,
        ">0.4": sum(1 for v in vals if v > 0.4) / n,
        ">0.6": sum(1 for v in vals if v > 0.6) / n,
    }


def build_openrouter_batch_embedder(model: str, dim: int) -> Optional[callable]:
    """Best-effort batch embedder for OpenRouter embeddings.

    Falls back to None when OpenAI SDK or API key is not available.
    """

    if OpenAI is None:
        return None

    api_key = os.getenv("OPENROUTER_EMBEDDING_API_KEY") or os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        return None

    base = (
        os.getenv("OPENROUTER_EMBEDDING_API_BASE")
        or os.getenv("OPENROUTER_BASE_URL")
        or "https://openrouter.ai/api/v1"
    )

    try:
        client = OpenAI(api_key=api_key, base_url=base)
    except Exception:
        return None

    def _embed_many(texts: List[str]) -> List[List[float]]:
        if not texts:
            return []
        try:
            resp = client.embeddings.create(model=model, input=texts)
        except Exception:
            return [[0.0] * dim for _ in texts]

        data = getattr(resp, "data", None) or []
        out: List[List[float]] = []
        for item in data:
            vec = getattr(item, "embedding", None) or []
            try:
                v = [float(x) for x in vec]
            except Exception:
                v = [0.0] * dim
            if len(v) > dim:
                v = v[:dim]
            elif len(v) < dim:
                v = v + [0.0] * (dim - len(v))
            out.append(v)

        while len(out) < len(texts):
            out.append([0.0] * dim)
        return out

    return _embed_many


def main() -> None:
    parser = argparse.ArgumentParser(description="LoCoMo-10 embedding sanity check")
    parser.add_argument(
        "--samples",
        type=int,
        default=30,
        help="number of QA items to sample (with evidence)",
    )
    parser.add_argument(
        "--neg-per-query",
        type=int,
        default=10,
        help="number of negative turns to sample per question",
    )
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    if not LOCOMO_PATH.exists():
        raise SystemExit(f"LoCoMo dataset not found at {LOCOMO_PATH}")

    print(f"Loading LoCoMo dataset from: {LOCOMO_PATH}")
    qa_pairs, id_to_text = load_locomo_dataset(LOCOMO_PATH)

    if not qa_pairs:
        raise SystemExit("No QA pairs with valid evidence found in dataset")

    random.seed(args.seed)
    if args.samples > 0 and len(qa_pairs) > args.samples:
        qa_pairs = random.sample(qa_pairs, args.samples)

    print(f"Total QA pairs with evidence: {len(qa_pairs)}")
    print(f"Total dialogue turns indexed: {len(id_to_text)}")

    env_provider = (os.getenv("EMBEDDING_PROVIDER") or "").strip() or "<default/hash>"
    env_model = (
        os.getenv("EMBEDDING_MODEL")
        or os.getenv("OPENAI_EMBEDDING_MODEL")
        or os.getenv("OPENROUTER_EMBEDDING_MODEL")
        or "<default>"
    )
    emb_settings_a = load_embedding_settings()
    provider_a = (emb_settings_a or {}).get("provider") or env_provider
    model_a = (emb_settings_a or {}).get("model") or env_model

    dim_a = 2048
    if isinstance(emb_settings_a, dict):
        try:
            dim_a = int(emb_settings_a.get("dim") or dim_a)
        except Exception:
            dim_a = 2048

    emb_settings_b: Dict[str, object] = {
        "provider": "openrouter",
        "model": "openai/text-embedding-3-large",
        "dim": dim_a,
    }

    print("Embedding A (from memory.config):")
    print(f"  provider: {provider_a}, model: {model_a}")
    print("Embedding B (OpenRouter A/B candidate):")
    print(f"  provider: openrouter, model: openai/text-embedding-3-large, dim: {dim_a}")
    print("  NOTE: ensure OPENROUTER_API_KEY or OPENROUTER_EMBEDDING_API_KEY is set in env")

    embed_a = build_embedding_from_settings(emb_settings_a)
    embed_b = build_embedding_from_settings(emb_settings_b)
    batch_embed_b = build_openrouter_batch_embedder(str(emb_settings_b["model"]), dim_a)

    def embed_text_a(s: str) -> List[float]:
        try:
            return embed_a(s or "")
        except Exception:
            return []

    def embed_text_b(s: str) -> List[float]:
        try:
            return embed_b(s or "")
        except Exception:
            return []

    # ---- Precompute negatives per QA (shared for A/B) ----
    all_ids = list(id_to_text.keys())
    per_qa_neg_ids: List[List[str]] = []
    for qa in qa_pairs:
        ev_ids = [eid for eid in qa.evidence_ids if eid in id_to_text]
        if args.neg_per_query > 0 and len(all_ids) > len(ev_ids):
            pool = [i for i in all_ids if i not in ev_ids]
            k = min(args.neg_per_query, len(pool))
            per_qa_neg_ids.append(random.sample(pool, k))
        else:
            per_qa_neg_ids.append([])

    # ---- Collect unique texts used by this evaluation ----
    ordered_texts: List[str] = []
    seen_texts: set[str] = set()

    for qa, neg_ids in zip(qa_pairs, per_qa_neg_ids):
        if qa.question not in seen_texts:
            seen_texts.add(qa.question)
            ordered_texts.append(qa.question)
        ev_ids = [eid for eid in qa.evidence_ids if eid in id_to_text]
        for eid in ev_ids:
            t = id_to_text[eid]
            if t not in seen_texts:
                seen_texts.add(t)
                ordered_texts.append(t)
        for nid in neg_ids:
            t = id_to_text[nid]
            if t not in seen_texts:
                seen_texts.add(t)
                ordered_texts.append(t)

    # ---- Embed texts for A (per-text, with caching) ----
    vecs_a: Dict[str, List[float]] = {}
    for t in ordered_texts:
        v = embed_text_a(t)
        if v:
            vecs_a[t] = v

    # ---- Embed texts for B (prefer batched OpenRouter client) ----
    vecs_b: Dict[str, List[float]] = {}
    if batch_embed_b is not None:
        batch_size = 16
        for i in range(0, len(ordered_texts), batch_size):
            chunk = ordered_texts[i : i + batch_size]
            vectors = batch_embed_b(chunk)
            for s, v in zip(chunk, vectors):
                if v:
                    vecs_b[s] = v
    else:
        for t in ordered_texts:
            v = embed_text_b(t)
            if v:
                vecs_b[t] = v

    pos_sims_a: List[float] = []
    neg_sims_a: List[float] = []
    pos_sims_b: List[float] = []
    neg_sims_b: List[float] = []

    # ---- Compute cosine similarities using precomputed vectors ----
    for qa, neg_ids in zip(qa_pairs, per_qa_neg_ids):
        q_text = qa.question
        q_vec_a = vecs_a.get(q_text)
        q_vec_b = vecs_b.get(q_text)
        if not q_vec_a and not q_vec_b:
            continue

        ev_ids = [eid for eid in qa.evidence_ids if eid in id_to_text]
        for eid in ev_ids:
            text = id_to_text[eid]
            t_vec_a = vecs_a.get(text)
            t_vec_b = vecs_b.get(text)
            if q_vec_a is not None and t_vec_a is not None:
                pos_sims_a.append(cosine(q_vec_a, t_vec_a))
            if q_vec_b is not None and t_vec_b is not None:
                pos_sims_b.append(cosine(q_vec_b, t_vec_b))

        for nid in neg_ids:
            text = id_to_text[nid]
            t_vec_a = vecs_a.get(text)
            t_vec_b = vecs_b.get(text)
            if q_vec_a is not None and t_vec_a is not None:
                neg_sims_a.append(cosine(q_vec_a, t_vec_a))
            if q_vec_b is not None and t_vec_b is not None:
                neg_sims_b.append(cosine(q_vec_b, t_vec_b))

    print("\n=== Embedding A: question vs evidence turns ===")
    pos_summary_a = summarize(pos_sims_a)
    neg_summary_a = summarize(neg_sims_a)
    print("Positive pairs (label=1):")
    for k, v in pos_summary_a.items():
        print(f"  {k:>5}: {v:.4f}" if isinstance(v, float) else f"  {k:>5}: {v}")

    print("\nNegative pairs (random non-evidence turns, label=0):")
    for k, v in neg_summary_a.items():
        print(f"  {k:>5}: {v:.4f}" if isinstance(v, float) else f"  {k:>5}: {v}")

    print("\n=== Embedding B: question vs evidence turns ===")
    pos_summary_b = summarize(pos_sims_b)
    neg_summary_b = summarize(neg_sims_b)
    print("Positive pairs (label=1):")
    for k, v in pos_summary_b.items():
        print(f"  {k:>5}: {v:.4f}" if isinstance(v, float) else f"  {k:>5}: {v}")

    print("\nNegative pairs (random non-evidence turns, label=0):")
    for k, v in neg_summary_b.items():
        print(f"  {k:>5}: {v:.4f}" if isinstance(v, float) else f"  {k:>5}: {v}")


if __name__ == "__main__":
    main()
