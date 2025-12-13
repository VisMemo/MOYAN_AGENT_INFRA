#!/usr/bin/env python3
"""
[Step 1: 事实抽取] LoCoMo → FactItems 抽取脚本

**作用**:
- 作为 Pipeline 的第一步，负责从原始对话文本中挖掘长期记忆。
- 调用 LLM (OpenRouter) 将非结构化对话转换为结构化的 FactItem 对象。
- 执行关键的“时空解析” (Temporal Resolution)，将相对时间转换为绝对时间。

**输入**: benchmark/datasets/raw/locomo/dataset/locomo10.json
**输出**: benchmark/datasets/converted/text_pipeline/facts_locomo.jsonl
**核心逻辑**:
- 分批读取 Session 对话
- 使用 Temporal-Aware Prompt 进行抽取
- 输出包含 temporal_grounding 的结构化数据
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

from .schema import FactItem, factitem_from_dict


def _load_locomo_samples(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return json.load(f)


def _get_sorted_sessions(sample: Dict[str, Any]) -> List[tuple[int, str, List[Dict[str, Any]]]]:
    """获取排序后的 sessions 列表，返回 (session_idx, date_time, turns)."""
    conv = sample.get("conversation", {})
    sessions: List[tuple[int, str, List[Dict[str, Any]]]] = []
    for k, v in conv.items():
        if not k.startswith("session_") or k.endswith("_date_time"):
            continue
        try:
            idx = int(k.split("_", 1)[1])
        except Exception:
            continue
        if isinstance(v, list):
            date_key = f"{k}_date_time"
            date_time = conv.get(date_key, "")
            sessions.append((idx, date_time, v))
    sessions.sort(key=lambda x: x[0])
    return sessions


def _build_session_batch_context(
    sample: Dict[str, Any],
    session_indices: List[int],
) -> str:
    """将指定的 sessions 拼成 Prompt 友好的文本（分批抽取用）."""
    parts: List[str] = []
    sample_id = sample.get("sample_id", "conv-0")
    conv = sample.get("conversation", {})
    speaker_a = conv.get("speaker_a", "Speaker_A")
    speaker_b = conv.get("speaker_b", "Speaker_B")

    parts.append(f"Sample ID: {sample_id}")
    parts.append(f"Speakers: A={speaker_a}, B={speaker_b}")
    parts.append(f"Sessions included: {session_indices}")
    parts.append("Dialogue:")

    all_sessions = _get_sorted_sessions(sample)
    session_map = {s[0]: (s[1], s[2]) for s in all_sessions}

    for sess_idx in session_indices:
        if sess_idx not in session_map:
            continue
        date_time, turns = session_map[sess_idx]
        parts.append(f"\n[Session {sess_idx}] ({date_time})")
        for t in turns:
            dia_id = t.get("dia_id", "")
            speaker = t.get("speaker", "")
            text = t.get("text", "")
            if t.get("blip_caption"):
                text = f"{text} [Image: {t['blip_caption']}]"
            parts.append(f"{dia_id} {speaker}: {text}")

    return "\n".join(parts)


def _build_prompt(context: str) -> List[Dict[str, str]]:
    """构造用于事实抽取的 Chat Prompt.

    输出 Schema 对齐 docs/文本记忆统一接入方案 的 v2 版本，包含 speaker/importance/mentions。
    """

    system = (
        "You are a specialized Temporal-Aware Memory Extraction Assistant.\n"
        "Your goal is to extract long-term memories from a multi-session dialogue, while meticulously preserving TEMPORAL and ENTITY details.\n\n"
        "CORE TASK:\n"
        "Extract facts, preferences, tasks, and rules that are worth remembering for future interactions.\n"
        "Crucially, you must RESOLVE relative time expressions (e.g., 'last Friday', 'tomorrow') into ABSOLUTE dates based on the session timestamp provided in the context.\n\n"
        "STRICT RULES:\n"
        "1. **Time Resolution (CRITICAL)**: \n"
        "   - The context provides headers like `[Session X] (YYYY-MM-DD HH:MM)`. Use this as the reference time (Reference Time).\n"
        "   - If a speaker says 'last Friday', calculate the actual date based on the Reference Time.\n"
        "   - Store this in the `temporal_grounding` field.\n"
        "2. **Detail Preservation**:\n"
        "   - Do NOT generalize specific entities. \n"
        "   - BAD: 'She read a book about a spider.'\n"
        "   - GOOD: 'She read the book \"Charlotte\'s Web\".'\n"
        "   - BAD: 'She went to a meeting recently.'\n"
        "   - GOOD: 'She went to an adoption council meeting on Friday, July 7th, 2023.'\n"
        "3. **Schema Definition**:\n"
        "   - op: \"ADD\"\n"
        "   - type: \"fact\" | \"preference\" | \"task\" | \"rule\"\n"
        "   - statement: concise but detailed natural language (include the resolved date if applicable)\n"
        "   - speaker: \"A\" | \"B\" | \"Both\" | \"Unknown\"\n"
        "   - importance: \"low\" | \"medium\" | \"high\"\n"
        "   - status: \"open\" | \"done\" | \"cancelled\" | \"n/a\"\n"
        "   - scope: \"permanent\" | \"until_changed\" | \"temporary\"\n"
        "   - source_turn_ids: [\"D#:N\", ...]\n"
        "   - mentions: [\"Entity1\", \"Entity2\"]\n"
        "   - temporal_grounding: LIST of objects. Each object:\n"
        "       - text: the raw text (e.g., \"last Friday\")\n"
        "       - reference_time: the session date (e.g., \"2023-07-15\")\n"
        "       - estimated: the calculated absolute date (e.g., \"2023-07-07\")\n"
        "       - confidence: \"high\" | \"medium\" | \"low\"\n\n"
        "4. **Output Format**:\n"
        "   Return ONLY valid JSON wrapping the list in a root object `{\"facts\": [...]}`.\n"
    )

    user = (
        "Here is the dialogue context. Note the Session Timestamps.\n"
        "Extract memories now. Focus on resolving times and keeping specific names/titles.\n\n"
        f"{context}\n\n"
        "Output JSON only."
    )

    return [
        {"role": "system", "content": system},
        {"role": "user", "content": user},
    ]


def _call_openrouter_chat(messages: List[Dict[str, str]], model: str) -> Optional[Dict[str, Any]]:
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        print("⚠️  OPENROUTER_API_KEY not set, skip LLM call (dry-run).")
        return None

    url = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/") + "/chat/completions"

    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.0,
        "response_format": {"type": "json_object"},
    }
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    resp = requests.post(url, headers=headers, json=payload, timeout=60)
    resp.raise_for_status()
    data = resp.json()
    try:
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, str):
            return json.loads(content)
        # 部分兼容：content 也可能是 list[dict]
        if isinstance(content, list):
            text_parts = [c.get("text", "") for c in content if isinstance(c, dict)]
            merged = "".join(text_parts)
            return json.loads(merged)
    except Exception as exc:  # noqa: BLE001
        raise RuntimeError(f"Failed to parse OpenRouter response: {exc}; raw={data}") from exc
    return None


def _extract_facts_for_batch(
    sample: Dict[str, Any],
    session_indices: List[int],
    model: str,
) -> List[FactItem]:
    """对一批 sessions 进行抽取。"""
    context = _build_session_batch_context(sample, session_indices)
    messages = _build_prompt(context)
    try:
        raw = _call_openrouter_chat(messages, model=model)
    except Exception as exc:
        print(f"    ❌ Batch failed: {exc}")
        return []
    if raw is None:
        return []
    items = raw.get("facts") or []
    results: List[FactItem] = []
    for item in items:
        try:
            fi = factitem_from_dict(item)
            if not fi.statement:
                continue
            fi.source_sample_id = fi.source_sample_id or sample.get("sample_id")
            results.append(fi)
        except Exception as exc:  # noqa: BLE001
            print(f"    ⚠️  skip malformed: {exc}")
    return results


def extract_facts_for_sample(
    sample: Dict[str, Any],
    model: str,
    batch_sessions: int = 5,
    max_sessions: int = 0,
) -> List[FactItem]:
    """分批抽取事实。
    
    Args:
        sample: LoCoMo sample dict
        model: OpenRouter model name
        batch_sessions: 每批处理的 session 数量（默认 5）
        max_sessions: 最多处理多少个 session（0 = 全部）
    
    Returns:
        合并后的所有 FactItems
    """
    all_sessions = _get_sorted_sessions(sample)
    all_indices = [s[0] for s in all_sessions]
    
    if max_sessions > 0:
        all_indices = all_indices[:max_sessions]
    
    # 分批处理
    all_facts: List[FactItem] = []
    num_batches = (len(all_indices) + batch_sessions - 1) // batch_sessions
    
    for batch_idx in range(num_batches):
        start = batch_idx * batch_sessions
        end = min(start + batch_sessions, len(all_indices))
        batch_indices = all_indices[start:end]
        
        print(f"    Batch {batch_idx+1}/{num_batches}: sessions {batch_indices}")
        batch_facts = _extract_facts_for_batch(sample, batch_indices, model)
        print(f"      → {len(batch_facts)} facts")
        all_facts.extend(batch_facts)
    
    return all_facts


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract long-term facts from LoCoMo dialogues (experimental).")
    parser.add_argument(
        "--input",
        type=str,
        default="benchmark/datasets/raw/locomo/dataset/locomo10.json",
        help="Path to locomo10.json",
    )
    parser.add_argument(
        "--output",
        type=str,
        default="benchmark/datasets/converted/text_pipeline/facts_locomo.jsonl",
        help="Output JSONL path for FactItems",
    )
    parser.add_argument(
        "--model",
        type=str,
        default="google/gemini-2.5-flash-lite",
        help="OpenRouter chat model name (will be sent as-is).",
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=0,
        help="Optional limit on number of samples (0 = all).",
    )
    parser.add_argument(
        "--max-sessions",
        type=int,
        default=0,
        help="Optional limit on sessions per sample (0 = all).",
    )
    parser.add_argument(
        "--batch-sessions",
        type=int,
        default=5,
        help="Number of sessions per batch (default: 5).",
    )
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    samples = _load_locomo_samples(input_path)
    if args.limit and args.limit > 0:
        samples = samples[: args.limit]

    print(f"📥 Loaded {len(samples)} LoCoMo samples from {input_path}")
    print(f"🧠 Using OpenRouter model: {args.model}")
    print(f"📋 Batch size: {args.batch_sessions} sessions/batch")
    if args.max_sessions > 0:
        print(f"📋 Max sessions per sample: {args.max_sessions}")

    total_items = 0
    with output_path.open("w", encoding="utf-8") as f:
        for idx, sample in enumerate(samples):
            sid = sample.get("sample_id", f"conv-{idx}")
            num_sessions = len(_get_sorted_sessions(sample))
            print(f"\n=== Sample {idx+1}/{len(samples)} — {sid} ({num_sessions} sessions) ===")
            facts = extract_facts_for_sample(
                sample,
                model=args.model,
                batch_sessions=args.batch_sessions,
                max_sessions=args.max_sessions,
            )
            print(f"  Total: {len(facts)} facts")
            total_items += len(facts)
            for fi in facts:
                rec = {
                    "op": fi.op,
                    "type": fi.fact_type,
                    "statement": fi.statement,
                    "title": fi.title,
                    "id": fi.id,
                    "status": fi.status,
                    "scope": fi.scope,
                    "valid_from": fi.valid_from,
                    "valid_to": fi.valid_to,
                    "source_sample_id": fi.source_sample_id,
                    "source_session_id": fi.source_session_id,
                    "source_turn_ids": fi.source_turn_ids,
                    "rationale": fi.rationale,
                    # v2 新增字段
                    "speaker": fi.speaker,
                    "importance": fi.importance,
                    "mentions": fi.mentions,
                    "extra": fi.extra,
                }
                f.write(json.dumps(rec, ensure_ascii=False) + "\n")

    print(f"\n✅ Done. Wrote {total_items} fact items to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

