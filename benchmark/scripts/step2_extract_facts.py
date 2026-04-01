#!/usr/bin/env python3
"""
[Step 2: LLM 抽取 Fact] LoCoMo → FactItems 抽取脚本 (V2 - 增强版)

**改进点**:
- 添加 Few-Shot 示例，确保 temporal_grounding 字段稳定输出
- Speaker 使用具体人名而非 A/B
- 强制在 statement 中包含绝对日期
- 增加时间计算示例

**输入**: data/raw/locomo10.json
**输出**: data/step2_facts/conv26/facts.jsonl
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests

try:
    from benchmark.scripts.schema import FactItem, factitem_from_dict
except ModuleNotFoundError:
    _REPO_ROOT = Path(__file__).resolve().parents[2]
    if str(_REPO_ROOT) not in sys.path:
        sys.path.insert(0, str(_REPO_ROOT))
    from benchmark.scripts.schema import FactItem, factitem_from_dict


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


def _normalize_reference_time(dt_str: str) -> str:
    """将 LoCoMo 的 session date_time 规范为 'YYYY-MM-DD HH:MM'，失败则返回原字符串。"""
    if not dt_str:
        return ""
    try:
        match = re.match(
            r"(\d+):(\d+)\s*(am|pm)\s+on\s+(\d+)\s+(\w+),?\s*(\d{4})",
            dt_str.strip(),
            re.I,
        )
        if match:
            hour, minute, ampm, day, month_name, year = match.groups()
            hour_i = int(hour)
            minute_i = int(minute)
            if ampm.lower() == "pm" and hour_i != 12:
                hour_i += 12
            elif ampm.lower() == "am" and hour_i == 12:
                hour_i = 0

            months = {
                "january": 1,
                "february": 2,
                "march": 3,
                "april": 4,
                "may": 5,
                "june": 6,
                "july": 7,
                "august": 8,
                "september": 9,
                "october": 10,
                "november": 11,
                "december": 12,
            }
            month_i = months.get(month_name.lower(), 1)
            dt = datetime(int(year), month_i, int(day), hour_i, minute_i)
            return dt.strftime("%Y-%m-%d %H:%M")
    except Exception:
        pass
    return dt_str.strip()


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
        ref_time = _normalize_reference_time(str(date_time))
        parts.append(f"\n[Session {sess_idx}] (Reference Time: {ref_time})")
        for t in turns:
            dia_id = t.get("dia_id", "")
            speaker = t.get("speaker", "")
            text = t.get("text", "")
            if t.get("blip_caption"):
                text = f"{text} [Image: {t['blip_caption']}]"
            parts.append(f"{dia_id} {speaker}: {text}")

    return "\n".join(parts)


# ============================================================================
# V2 改进: 增强 Prompt with Few-Shot Examples
# ============================================================================

SYSTEM_PROMPT = """You are a specialized Temporal-Aware Memory Extraction Assistant.
Your goal is to extract long-term memories from a multi-session dialogue, while meticulously preserving TEMPORAL and ENTITY details.

## CORE TASK
Extract facts, preferences, tasks, and rules that are worth remembering for future interactions.
**CRITICAL**: You MUST resolve ALL relative time expressions into ABSOLUTE dates.

## STRICT RULES

### Rule 1: Time Resolution (MANDATORY)
- Each session header shows: `[Session X] (Reference Time: YYYY-MM-DD HH:MM)`
- You MUST calculate absolute dates for ANY time expression:
  - "yesterday" → Reference Time minus 1 day
  - "last Friday" → Find the most recent Friday before Reference Time
  - "last week" → Reference Time minus 7 days (approximate)
  - "last year" → Reference Time minus 1 year
  - "next month" → Reference Time plus ~30 days
- The calculated date MUST appear in BOTH:
  1. The `statement` field (e.g., "Caroline attended a meeting on May 7, 2023")
  2. The `temporal_grounding` array (structured format)

### Rule 2: Speaker Names (MANDATORY)
- Use the ACTUAL speaker names provided in the context header (e.g., "Caroline", "Melanie")
- Do NOT use "A" or "B" - use the real names
- If both speakers are involved, use "Both"

### Rule 3: Detail Preservation
- Do NOT generalize specific entities
- BAD: "She read a book about a spider."
- GOOD: "Melanie loved reading 'Charlotte's Web' as a child."
- BAD: "She went to a meeting recently."
- GOOD: "Caroline attended an LGBTQ support group on May 7, 2023."

### Rule 4: Entity Extraction (mentions field)
- Extract ALL named entities: people, places, books, organizations, events
- Include specific names, titles, locations mentioned

### Rule 5: Image Description Handling
- Messages may contain `[Image: <description>]` tags with visual descriptions
- **Key principles**:
  1. **Speaker's words take precedence** - if speaker says "sunrise" but image says "sunset", use "sunrise"
  2. **Extract valuable visual details** - book titles, painting subjects, locations shown in images
  3. **Never infer time from images** - time must come from speaker's words or session reference
- When to extract from images:
  - Book covers showing titles (e.g., [Image: book cover 'Becoming Nicole'])
  - Artwork subjects (e.g., [Image: painting of sunflowers])
  - Specific locations or events captured
- Example:
  - Text: "Look at my latest painting!" + [Image: sunset over ocean with warm orange colors]
  - GOOD: Extract "painted a sunset over ocean scene"

## OUTPUT SCHEMA (JSON)

```json
{
  "facts": [
    {
      "op": "ADD",
      "type": "fact" | "preference" | "task" | "rule",
      "statement": "Concise statement with ABSOLUTE DATE included",
      "speaker": "ActualName" | "Both" | "Unknown",
      "importance": "low" | "medium" | "high",
      "status": "open" | "done" | "cancelled" | "n/a",
      "scope": "permanent" | "until_changed" | "temporary",
      "source_turn_ids": ["D1:3", "D1:5"],
      "mentions": ["Entity1", "Entity2"],
      "temporal_grounding": [
        {
          "text": "original time expression",
          "reference_time": "session date YYYY-MM-DD",
          "estimated": "calculated absolute date YYYY-MM-DD",
          "confidence": "high" | "medium" | "low"
        }
      ]
    }
  ]
}
```

## FEW-SHOT EXAMPLE

### Input:
```
Sample ID: conv-99
Speaker A Name: Alice
Speaker B Name: Bob

[Session 1] (Reference Time: 2023-05-08 14:00)
D1:1 Alice: Hey Bob! I went to the LGBTQ support group yesterday. It was amazing!
D1:2 Bob: That's great! I ran a charity race last Saturday. It was for mental health awareness.
D1:3 Alice: Awesome! By the way, I'm reading "Becoming Nicole" - such an inspiring book.
D1:4 Bob: Nice! I loved "Charlotte's Web" as a kid. We're planning to go camping next month.
D1:5 Alice: Check out my new painting! [Image: a vibrant painting of sunflowers in a garden with warm yellow and orange tones]
```

### Output:
```json
{
  "facts": [
    {
      "op": "ADD",
      "type": "fact",
      "statement": "Alice attended an LGBTQ support group on May 7, 2023, and found it amazing.",
      "speaker": "Alice",
      "importance": "high",
      "status": "done",
      "scope": "permanent",
      "source_turn_ids": ["D1:1"],
      "mentions": ["LGBTQ support group"],
      "temporal_grounding": [
        {
          "text": "yesterday",
          "reference_time": "2023-05-08",
          "estimated": "2023-05-07",
          "confidence": "high"
        }
      ]
    },
    {
      "op": "ADD",
      "type": "fact",
      "statement": "Bob ran a charity race for mental health awareness on May 6, 2023 (Saturday).",
      "speaker": "Bob",
      "importance": "medium",
      "status": "done",
      "scope": "permanent",
      "source_turn_ids": ["D1:2"],
      "mentions": ["charity race", "mental health awareness"],
      "temporal_grounding": [
        {
          "text": "last Saturday",
          "reference_time": "2023-05-08",
          "estimated": "2023-05-06",
          "confidence": "high"
        }
      ]
    },
    {
      "op": "ADD",
      "type": "preference",
      "statement": "Alice is reading 'Becoming Nicole' and finds it inspiring.",
      "speaker": "Alice",
      "importance": "medium",
      "status": "open",
      "scope": "temporary",
      "source_turn_ids": ["D1:3"],
      "mentions": ["Becoming Nicole"],
      "temporal_grounding": []
    },
    {
      "op": "ADD",
      "type": "preference",
      "statement": "Bob loved reading 'Charlotte's Web' as a child.",
      "speaker": "Bob",
      "importance": "low",
      "status": "n/a",
      "scope": "permanent",
      "source_turn_ids": ["D1:4"],
      "mentions": ["Charlotte's Web"],
      "temporal_grounding": []
    },
    {
      "op": "ADD",
      "type": "task",
      "statement": "Bob and his family are planning to go camping in June 2023.",
      "speaker": "Bob",
      "importance": "medium",
      "status": "open",
      "scope": "temporary",
      "source_turn_ids": ["D1:4"],
      "mentions": ["camping"],
      "temporal_grounding": [
        {
          "text": "next month",
          "reference_time": "2023-05-08",
          "estimated": "2023-06",
          "confidence": "medium"
        }
      ]
    },
    {
      "op": "ADD",
      "type": "preference",
      "statement": "Alice painted a vibrant sunflower garden scene with warm yellow and orange tones.",
      "speaker": "Alice",
      "importance": "medium",
      "status": "n/a",
      "scope": "permanent",
      "source_turn_ids": ["D1:5"],
      "mentions": ["painting", "sunflowers"],
      "temporal_grounding": []
    }
  ]
}
```

## IMPORTANT REMINDERS
1. EVERY fact with a time expression MUST have `temporal_grounding` filled
2. EVERY `statement` with a time reference MUST include the calculated absolute date
3. Use REAL speaker names from the context header, NOT "A" or "B"
4. Return ONLY valid JSON, no markdown code blocks in the output
"""

USER_PROMPT_TEMPLATE = """Now extract memories from this dialogue. Follow the schema and examples exactly.

{context}

Remember:
- Calculate ALL dates from relative expressions
- Use speaker NAMES (not A/B)
- Fill temporal_grounding for ANY time-related fact
- Include absolute dates in statements

Output JSON only (no markdown):"""


def _build_prompt(context: str) -> List[Dict[str, str]]:
    """构造用于事实抽取的 Chat Prompt (V2 增强版)."""
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": USER_PROMPT_TEMPLATE.format(context=context)},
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
    resp = requests.post(url, headers=headers, json=payload, timeout=120)
    resp.raise_for_status()
    data = resp.json()
    try:
        content = data["choices"][0]["message"]["content"]
        if isinstance(content, str):
            return json.loads(content)
        if isinstance(content, list):
            text_parts = [c.get("text", "") for c in content if isinstance(c, dict)]
            merged = "".join(text_parts)
            return json.loads(merged)
    except Exception as exc:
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
    sample_id = sample.get("sample_id", "")
    for item in items:
        try:
            fi = factitem_from_dict(item)
            if not fi.statement:
                continue
            fi.source_sample_id = sample_id
            results.append(fi)
        except Exception as exc:
            print(f"      ⚠️  Skip invalid item: {exc}")
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description="Extract facts from LoCoMo dialogues (V2 Enhanced).")
    parser.add_argument("--input", type=str, default="data/raw/locomo10.json")
    parser.add_argument("--output", type=str, default="data/step2_facts/conv26/facts.jsonl")
    parser.add_argument("--model", type=str, default="google/gemini-2.5-flash")
    parser.add_argument("--limit", type=int, default=None, help="Limit number of samples to process")
    parser.add_argument("--max-sessions", type=int, default=None, help="Max sessions per sample")
    parser.add_argument("--batch-sessions", type=int, default=3, help="Sessions per LLM call")
    parser.add_argument("--sample-filter", type=str, default=None, help="Only process this sample_id")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    samples = _load_locomo_samples(input_path)
    if args.sample_filter:
        print(f"🔍 Filtering for sample: {args.sample_filter}")
        samples = [s for s in samples if s.get("sample_id") == args.sample_filter]
    if args.limit:
        samples = samples[: args.limit]

    print(f"📥 Loaded {len(samples)} LoCoMo samples from {input_path}")
    print(f"🧠 Using OpenRouter model: {args.model}")
    print(f"📋 Batch size: {args.batch_sessions} sessions/batch")
    print(f"✨ V2 Enhanced Prompt with Few-Shot Examples")

    all_facts: List[FactItem] = []

    for idx, sample in enumerate(samples):
        sample_id = sample.get("sample_id", f"sample-{idx}")
        sessions = _get_sorted_sessions(sample)
        total_sessions = len(sessions)
        if args.max_sessions:
            sessions = sessions[: args.max_sessions]
            total_sessions = len(sessions)

        print(f"\n=== Sample {idx + 1}/{len(samples)} — {sample_id} ({total_sessions} sessions) ===")

        session_indices = [s[0] for s in sessions]
        batches = [
            session_indices[i : i + args.batch_sessions]
            for i in range(0, len(session_indices), args.batch_sessions)
        ]

        sample_facts: List[FactItem] = []
        for bi, batch in enumerate(batches):
            print(f"    Batch {bi + 1}/{len(batches)}: sessions {batch}")
            facts = _extract_facts_for_batch(sample, batch, args.model)
            print(f"      → {len(facts)} facts")
            sample_facts.extend(facts)

        print(f"  Total: {len(sample_facts)} facts")
        all_facts.extend(sample_facts)

    # 写入输出
    with output_path.open("w", encoding="utf-8") as f:
        for fi in all_facts:
            record = {
                "op": fi.op,
                "type": fi.fact_type,
                "statement": fi.statement,
                "speaker": fi.speaker,
                "importance": fi.importance,
                "status": fi.status,
                "scope": fi.scope,
                "source_sample_id": fi.source_sample_id,
                "source_turn_ids": fi.source_turn_ids,
                "mentions": fi.mentions,
                "temporal_grounding": fi.temporal_grounding,
                "rationale": fi.rationale,
            }
            f.write(json.dumps(record, ensure_ascii=False) + "\n")

    print(f"\n✅ Done. Wrote {len(all_facts)} fact items to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
