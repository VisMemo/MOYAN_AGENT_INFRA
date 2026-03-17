#!/usr/bin/env python3
"""
[Step 3: 会话摘要] 为 LoCoMo 对话生成全局摘要

**作用**:
- 使用 LLM 阅读整个会话上下文，生成结构化的 Session Summary。
- 这些 Summary 作为高层次的 Semantic 节点，帮助检索器在没有精确关键词匹配时（如“what did they talk about last week?”）定位到相关上下文。
- 填补 Fact（原子级）与 Event（事件级）之间的宏观语义空白。

**输入**: benchmark/datasets/raw/locomo/dataset/locomo10.json
**输出**: session_summary.json
"""

from __future__ import annotations

import argparse
import json
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

import requests


SESSION_SUMMARY_PROMPT = """You are a memory summarization assistant for a personal life-log system.
You will be given a multi-session dialogue between two speakers (A and B).
Your job is to create a comprehensive SESSION SUMMARY that captures the essence of this conversation.

The summary should include:
1. MAIN TOPICS: What subjects were discussed across all sessions
2. KEY EVENTS: Important things that happened or were mentioned
3. PREFERENCES & HABITS: Personal preferences, likes/dislikes, routines revealed
4. TASKS & PLANS: Any tasks, appointments, or future plans mentioned
5. RELATIONSHIP DYNAMICS: How the speakers relate to each other

RULES:
- Write in third person (e.g., "Speaker A mentioned...", "They discussed...")
- Be concise but comprehensive (aim for 200-400 words)
- Focus on information that would be useful for future conversations
- Include specific details (names, places, dates) when mentioned
- Organize by theme, not chronologically

Output format (JSON):
{
  "summary_text": "The comprehensive summary text here...",
  "main_topics": ["topic1", "topic2", ...],
  "key_entities": ["person1", "place1", "thing1", ...],
  "tasks_mentioned": ["task1", "task2", ...],
  "important_dates": ["date1", "date2", ...]
}
"""


def _load_locomo_sample(path: Path, sample_id: str) -> Optional[Dict[str, Any]]:
    """加载指定 sample_id 的数据。"""
    with path.open() as f:
        samples = json.load(f)
    for s in samples:
        if s.get("sample_id") == sample_id:
            return s
    return None


def _build_dialogue_context(sample: Dict[str, Any]) -> str:
    """将对话拼接成 LLM 可读的文本。"""
    parts: List[str] = []
    sample_id = sample.get("sample_id", "conv-0")
    conv = sample.get("conversation", {})
    speaker_a = conv.get("speaker_a", "Speaker_A")
    speaker_b = conv.get("speaker_b", "Speaker_B")

    parts.append(f"Sample ID: {sample_id}")
    parts.append(f"Speaker A: {speaker_a}")
    parts.append(f"Speaker B: {speaker_b}")
    parts.append("\n=== DIALOGUE ===\n")

    # 获取所有 sessions
    sessions = []
    for k, v in conv.items():
        if k.startswith("session_") and not k.endswith("_date_time"):
            try:
                idx = int(k.split("_", 1)[1])
                date_key = f"{k}_date_time"
                date_time = conv.get(date_key, "")
                if isinstance(v, list):
                    sessions.append((idx, date_time, v))
            except Exception:
                pass
    sessions.sort(key=lambda x: x[0])

    for sess_idx, date_time, turns in sessions:
        parts.append(f"\n[Session {sess_idx}] ({date_time})")
        for t in turns:
            dia_id = t.get("dia_id", "")
            speaker = t.get("speaker", "")
            text = t.get("text", "")
            if t.get("blip_caption"):
                text = f"{text} [Image: {t['blip_caption']}]"
            parts.append(f"{dia_id} {speaker}: {text}")

    return "\n".join(parts)


def _call_llm(messages: List[Dict[str, str]], model: str) -> Optional[Dict[str, Any]]:
    """调用 OpenRouter LLM。"""
    api_key = os.getenv("OPENROUTER_API_KEY")
    if not api_key:
        print("⚠️  OPENROUTER_API_KEY not set")
        return None

    url = os.getenv("OPENROUTER_BASE_URL", "https://openrouter.ai/api/v1").rstrip("/") + "/chat/completions"

    payload = {
        "model": model,
        "messages": messages,
        "temperature": 0.3,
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
            # 尝试直接解析
            try:
                return json.loads(content)
            except json.JSONDecodeError:
                # 尝试提取 JSON 块
                import re
                json_match = re.search(r'\{[\s\S]*\}', content)
                if json_match:
                    return json.loads(json_match.group())
                # 如果没有 JSON，返回纯文本格式
                return {"summary_text": content, "main_topics": [], "key_entities": []}
    except Exception as exc:
        raise RuntimeError(f"Failed to parse response: {exc}") from exc
    return None


def generate_session_summary(
    sample: Dict[str, Any],
    model: str = "google/gemini-2.0-flash-001",
) -> Dict[str, Any]:
    """为一个 sample 生成 Session Summary。"""
    context = _build_dialogue_context(sample)
    
    messages = [
        {"role": "system", "content": SESSION_SUMMARY_PROMPT},
        {"role": "user", "content": f"Please create a session summary for this dialogue:\n\n{context}\n\nOutput JSON only."},
    ]
    
    result = _call_llm(messages, model)
    if not result:
        return {}
    
    return result


def create_summary_entry(
    sample_id: str,
    summary_data: Dict[str, Any],
    event_ids: List[str],
) -> Dict[str, Any]:
    """创建 Summary 的 entry 格式。"""
    summary_text = summary_data.get("summary_text", "")
    main_topics = summary_data.get("main_topics", [])
    key_entities = summary_data.get("key_entities", [])
    
    # 将额外信息也加入内容
    enriched_text = summary_text
    if main_topics:
        enriched_text += f"\n\nMain topics: {', '.join(main_topics)}"
    if key_entities:
        enriched_text += f"\nKey entities: {', '.join(key_entities)}"
    
    return {
        "id": f"tmp-summary:{sample_id}",
        "kind": "semantic",
        "modality": "text",
        "contents": [enriched_text],
        "metadata": {
            "fact_type": "summary",
            "source": "locomo_text_pipeline",
            "source_sample_id": sample_id,
            "source_turn_ids": event_ids[:30],
            "main_topics": main_topics,
            "key_entities": key_entities,
            "tasks_mentioned": summary_data.get("tasks_mentioned", []),
            "importance": 0.9,
            "memory_domain": "dialog",
            "user_id": f"locomo_user_{sample_id}",
        }
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate Session Summary for LoCoMo dialogues.")
    parser.add_argument("--input", type=str, default="benchmark/datasets/raw/locomo/dataset/locomo10.json")
    parser.add_argument("--sample-id", type=str, default="conv-26", help="Sample ID to process")
    parser.add_argument("--output", type=str, default="benchmark/datasets/converted/text_fact_pipeline/session_summary.json")
    parser.add_argument("--model", type=str, default="google/gemini-2.0-flash-001")
    args = parser.parse_args()

    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    print(f"📥 Loading sample {args.sample_id} from {input_path}...")
    sample = _load_locomo_sample(input_path, args.sample_id)
    if not sample:
        print(f"❌ Sample {args.sample_id} not found")
        return 1

    print(f"\n📝 Generating Session Summary with {args.model}...")
    summary_data = generate_session_summary(sample, args.model)
    
    if not summary_data:
        print("❌ Failed to generate summary")
        return 1

    print(f"\n✅ Summary generated:")
    print(f"  - Text length: {len(summary_data.get('summary_text', ''))}")
    print(f"  - Main topics: {summary_data.get('main_topics', [])}")
    print(f"  - Key entities: {len(summary_data.get('key_entities', []))} items")

    # 获取 event IDs
    conv = sample.get("conversation", {})
    event_ids = []
    for k, v in conv.items():
        if k.startswith("session_") and not k.endswith("_date_time") and isinstance(v, list):
            for t in v:
                dia_id = t.get("dia_id", "")
                if dia_id:
                    event_ids.append(f"{args.sample_id}_{dia_id.replace(':', '_')}")
    
    # 创建 entry
    entry = create_summary_entry(args.sample_id, summary_data, event_ids)

    # 保存
    with output_path.open("w") as f:
        json.dump({"summary_data": summary_data, "entry": entry}, f, ensure_ascii=False, indent=2)
    
    print(f"\n💾 Saved to {output_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
