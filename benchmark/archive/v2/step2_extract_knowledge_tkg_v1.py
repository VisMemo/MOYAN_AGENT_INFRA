#!/usr/bin/env python3
# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "requests",
# ]
# ///
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

# Ensure repo root is importable when running as a script.
ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Reuse V1 Step2 helpers for session ordering and reference-time normalization.
from benchmark.scripts.step2_extract_facts import _get_sorted_sessions as _get_sorted_sessions  # type: ignore
from benchmark.scripts.step2_extract_facts import _normalize_reference_time as _normalize_ref_time  # type: ignore
from benchmark.archive.v2.schema import knowledge_item_from_dict


_PROMPT_PATH = Path(__file__).resolve().parent / "prompts" / "tkg_knowledge_extractor_system_prompt_v1.txt"
SYSTEM_PROMPT = _PROMPT_PATH.read_text(encoding="utf-8")


def _remove_code_blocks(content: str) -> str:
    s = (content or "").strip()
    if s.startswith("```") and s.endswith("```"):
        body = s.strip("`")
        if "\n" in body:
            body = body.split("\n", 1)[1]
        return body.strip()
    return s


def parse_knowledge_json(raw: str) -> List[Dict[str, Any]]:
    try:
        data = json.loads(_remove_code_blocks(raw))
    except Exception:
        return []
    items = data.get("knowledge")
    if not isinstance(items, list):
        return []
    out: List[Dict[str, Any]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        obj = knowledge_item_from_dict(it)
        if obj is None:
            continue
        out.append(
            {
                "statement": obj.statement,
                "fact_type": obj.fact_type,
                "speaker": obj.speaker,
                "importance": obj.importance,
                "status": obj.status,
                "scope": obj.scope,
                "source_turn_ids": list(obj.source_turn_ids or []),
                "mentions": list(obj.mentions or []),
                "temporal_grounding": list(obj.temporal_grounding or []),
                "rationale": obj.rationale,
            }
        )
    return out


def _build_context(sample: Dict[str, Any], session_indices: List[int]) -> str:
    sample_id = sample.get("sample_id", "conv-0")
    conv = sample.get("conversation", {})
    speaker_a = conv.get("speaker_a", "Speaker_A")
    speaker_b = conv.get("speaker_b", "Speaker_B")

    parts: List[str] = []
    parts.append(f"Sample ID: {sample_id}")
    parts.append(f"Speaker A Name: {speaker_a}")
    parts.append(f"Speaker B Name: {speaker_b}")
    parts.append(f"Sessions included: {session_indices}")
    parts.append("\n=== DIALOGUE ===")

    all_sessions = _get_sorted_sessions(sample)
    session_map = {s[0]: (s[1], s[2]) for s in all_sessions}
    for sess_idx in session_indices:
        if sess_idx not in session_map:
            continue
        date_time, turns = session_map[sess_idx]
        ref = _normalize_ref_time(str(date_time))
        if not ref:
            ref = datetime.now().strftime("%Y-%m-%d %H:%M")
        parts.append(f"\n[Session {sess_idx}] (Reference Time: {ref})")
        for t in turns:
            dia_id = t.get("dia_id", "")
            speaker = t.get("speaker", "")
            text = t.get("text", "")
            if t.get("blip_caption"):
                text = f"{text} [Image: {t['blip_caption']}]"
            parts.append(f"{dia_id} {speaker}: {text}")
    return "\n".join(parts)


def _call_llm(
    *,
    backend: str,
    api_key: str,
    model: str,
    system_prompt: str,
    user_prompt: str,
    timeout_s: int = 120,
) -> str:
    if backend == "dashscope":
        url = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    elif backend == "openrouter":
        url = "https://openrouter.ai/api/v1/chat/completions"
    else:
        raise ValueError(f"unsupported backend: {backend}")

    headers = {"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"}
    payload = {
        "model": model,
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


def main() -> int:
    # Disable proxies (same policy as V1 scripts).
    for key in ["http_proxy", "https_proxy", "HTTP_PROXY", "HTTPS_PROXY", "all_proxy", "ALL_PROXY"]:
        os.environ.pop(key, None)

    p = argparse.ArgumentParser(description="Benchmark V2 Step2: extract TKG knowledge from LoCoMo dialogue.")
    p.add_argument("--input", required=True, help="Path to locomo10.json")
    p.add_argument("--output-dir", required=True, help="Output directory")
    p.add_argument("--sample-filter", default=None, help="Optional sample_id (e.g. conv-26)")
    p.add_argument("--sessions", default="1", help="Comma-separated session indices to include (default: 1)")
    p.add_argument("--backend", default="dashscope", choices=["dashscope", "openrouter"])
    p.add_argument("--model", default="qwen-plus")
    p.add_argument("--api-key", default=None, help="API key (optional; falls back to env)")
    args = p.parse_args()

    input_path = Path(args.input)
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    samples = json.loads(input_path.read_text(encoding="utf-8"))
    if not isinstance(samples, list):
        raise SystemExit("input json must be a list")

    sample_filter = str(args.sample_filter or "").strip() or None
    sess_indices = [int(x) for x in str(args.sessions or "1").split(",") if str(x).strip().isdigit()]
    if not sess_indices:
        sess_indices = [1]

    api_key = args.api_key
    if not api_key:
        api_key = os.environ.get("DASHSCOPE_API_KEY" if args.backend == "dashscope" else "OPENROUTER_API_KEY", "")
    api_key = str(api_key or "").strip()
    if not api_key:
        raise SystemExit("missing api key (use --api-key or env)")

    written = 0
    out_path = out_dir / "knowledge.jsonl"
    with out_path.open("w", encoding="utf-8") as f:
        for sample in samples:
            if not isinstance(sample, dict):
                continue
            sid = str(sample.get("sample_id") or "").strip()
            if sample_filter and sid != sample_filter:
                continue
            ctx = _build_context(sample, sess_indices)
            raw = _call_llm(
                backend=args.backend,
                api_key=api_key,
                model=str(args.model),
                system_prompt=SYSTEM_PROMPT,
                user_prompt=ctx,
            )
            items = parse_knowledge_json(raw)
            record = {"sample_id": sid, "sessions": list(sess_indices), "knowledge": items}
            f.write(json.dumps(record, ensure_ascii=False) + "\n")
            written += 1
    print(f"✓ wrote {written} samples -> {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
