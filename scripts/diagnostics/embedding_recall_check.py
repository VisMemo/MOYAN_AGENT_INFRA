#!/usr/bin/env python3
from __future__ import annotations

"""
Embedding Recall Sanity Check

Purpose
- Confirm the local Jina embedding model loads correctly (no random-init fallback)
- Compare cosine similarities for near-synonyms vs. unrelated phrases (CN+EN)
- Print nearest neighbors for a few queries

Usage
  python scripts/diagnostics/embedding_recall_check.py \
      --model-path modules/memorization_agent/ops/models/jina-embeddings-v2-base-zh

Expected
- Dimension=768
- Self-similarity ~1.0; average cross-sim in a reasonable band (0.2~0.8)
"""

import argparse
import os
import numpy as np


def load_model(path: str):
    from sentence_transformers import SentenceTransformer  # type: ignore
    print(f"📦 Loading model from: {path}")
    # trust_remote_code=True is required for Jina custom implementation
    m = SentenceTransformer(path, trust_remote_code=True)
    print("✅ Model loaded")
    try:
        dim = m.get_sentence_embedding_dimension()
    except Exception:
        dim = None
    print(f"📊 Embedding dim: {dim}")
    return m


def cosine_sim(a: np.ndarray, b: np.ndarray) -> float:
    a = a / (np.linalg.norm(a) + 1e-12)
    b = b / (np.linalg.norm(b) + 1e-12)
    return float(np.dot(a, b))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-path", default="modules/memorization_agent/ops/models/jina-embeddings-v2-base-zh")
    args = ap.parse_args()

    model = load_model(args.model_path)

    tests = [
        # EN近义/同域
        ("tv remote control", "remote controller"),
        ("living room sofa", "couch in living room"),
        ("kitchen microwave oven", "cooking appliance"),
        ("office desk computer", "workstation monitor"),
        # CN近义/译名
        ("沙发", "sofa"),
        ("遥控器", "remote"),
        ("电视", "tv television"),
        ("客厅", "living room"),
        # 异域（应明显更低）
        ("kitchen microwave oven", "bedroom lamp"),
        ("office desk computer", "movie theater"),
    ]
    phrases = sorted(set([t for pair in tests for t in pair]))
    emb = model.encode(phrases, normalize_embeddings=True)
    print(f"🔢 Encoded {len(phrases)} phrases → shape={emb.shape}")

    # Map text to vector
    vec = {s: emb[i] for i, s in enumerate(phrases)}

    print("\n📈 Pairwise similarities:")
    for a, b in tests:
        sim = cosine_sim(vec[a], vec[b])
        print(f"  sim({a!r}, {b!r}) = {sim:.3f}")

    # Nearest neighbors for a few queries
    queries = ["沙发", "living room sofa", "kitchen microwave oven", "office desk computer"]
    corpus = phrases
    c_emb = np.stack([vec[s] for s in corpus], axis=0)

    print("\n🔎 Nearest neighbors:")
    for q in queries:
        qv = vec[q]
        sims = c_emb @ (qv / (np.linalg.norm(qv) + 1e-12))
        idx = np.argsort(-sims)[:5]
        print(f"  {q!r} →")
        for j in idx:
            print(f"    {corpus[j]!r}: {float(sims[j]):.3f}")

    # Basic stats
    sims_all = []
    for i in range(len(emb)):
        for j in range(i + 1, len(emb)):
            sims_all.append(float(emb[i] @ emb[j]))
    sims_all = np.array(sims_all)
    print("\n📊 Similarity distribution:")
    print(f"  mean={sims_all.mean():.3f} std={sims_all.std():.3f} min={sims_all.min():.3f} max={sims_all.max():.3f}")

    print("\n✅ Embedding sanity check finished.")


if __name__ == "__main__":
    main()

