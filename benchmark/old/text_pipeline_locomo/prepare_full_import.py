#!/usr/bin/env python3
"""
[Step 5: 数据打包] 准备完整的导入数据包

**作用**:
- 将前序步骤产生的所有碎片文件（Event, Fact, Summary, Speaker, Links）整合成两个最终文件。
- 对 ID 进行最终规范化（如添加 tmp-event: 前缀），确保服务端能正确处理。
- 为 Session Summary 添加 REFERENCES 边，将其挂载到前 10 个 Event 上。

**输入**: events_unified.jsonl, entries.jsonl, links.jsonl, session_summary.json
**输出**: 
- all_entries.jsonl (最终导入的节点列表)
- all_links.jsonl (最终导入的边列表)
"""

import json
from pathlib import Path
from collections import defaultdict
from typing import Any, Dict, List, Optional


def load_jsonl(path: Path) -> List[Dict[str, Any]]:
    with path.open() as f:
        return [json.loads(line) for line in f if line.strip()]


def save_jsonl(data: List[Dict[str, Any]], path: Path):
    with path.open("w") as f:
        for item in data:
            f.write(json.dumps(item, ensure_ascii=False) + "\n")


def load_llm_summary(sample_id: str) -> Optional[Dict[str, Any]]:
    """加载 LLM 生成的 Session Summary。"""
    summary_path = Path(f"benchmark/datasets/converted/text_fact_pipeline/session_summary.json")
    if not summary_path.exists():
        return None
    
    with summary_path.open() as f:
        data = json.load(f)
    
    return data.get("entry")


def main():
    base_dir = Path("benchmark/datasets/converted")
    output_dir = Path("benchmark/datasets/converted/text_fact_pipeline/full_import")
    output_dir.mkdir(parents=True, exist_ok=True)
    
    # 1. 加载 Event 数据
    print("📥 Loading Event data...")
    events_path = base_dir / "unified/events_unified.jsonl"
    all_events = load_jsonl(events_path)
    print(f"  Loaded {len(all_events)} events")
    
    # 过滤只保留 conv-26 的 Event（为了测试）
    conv26_events = [e for e in all_events 
                     if e.get("metadata", {}).get("sample_id") == "conv-26" 
                     and e.get("kind") == "event"]
    print(f"  Filtered {len(conv26_events)} conv-26 events")
    
    # 2. 加载 Fact 数据
    print("\n📥 Loading Fact data...")
    facts_path = base_dir / "text_fact_pipeline/import_ready/entries.jsonl"
    all_facts = load_jsonl(facts_path)
    # 过滤出 Fact（排除 speaker entity）
    facts = [f for f in all_facts if f.get("id", "").startswith("tmp-fact:")]
    speakers = [f for f in all_facts if f.get("id", "").startswith("tmp-entity:")]
    print(f"  Loaded {len(facts)} facts, {len(speakers)} speakers")
    
    # 3. 加载 LLM 生成的 Session Summary
    print("\n📝 Loading LLM-generated Session Summary...")
    summaries = []
    summary = load_llm_summary("conv-26")
    if summary:
        summaries.append(summary)
        print(f"  Loaded Session Summary: {len(summary.get('contents', [''])[0])} chars")
    else:
        print("  ⚠️ No LLM summary found, run generate_session_summary.py first")
    print(f"  Total summaries: {len(summaries)}")
    
    # 4. 准备 Event entries（添加占位 ID）
    print("\n📝 Preparing Event entries with placeholder IDs...")
    event_entries = []
    for e in conv26_events:
        event_id = e.get("id")
        if not event_id:
            continue
        # 添加 tmp- 前缀以便获取 id_map
        entry = {
            "id": f"tmp-event:{event_id}",
            "kind": "episodic",
            "modality": e.get("modality", "text"),
            "contents": e.get("contents", []),
            "metadata": {
                **e.get("metadata", {}),
                "event_id": event_id,
                "memory_domain": "dialog",
            }
        }
        event_entries.append(entry)
    print(f"  Prepared {len(event_entries)} event entries")
    
    # 5. 合并所有 entries
    all_entries = speakers + event_entries + facts + summaries
    print(f"\n📦 Total entries: {len(all_entries)}")
    print(f"  - Speakers: {len(speakers)}")
    print(f"  - Events: {len(event_entries)}")
    print(f"  - Facts: {len(facts)}")
    print(f"  - Summaries: {len(summaries)}")
    
    # 6. 加载并更新 Links
    print("\n📥 Loading Links...")
    links_path = base_dir / "text_fact_pipeline/import_ready/links.jsonl"
    original_links = load_jsonl(links_path)
    print(f"  Loaded {len(original_links)} original links")
    
    # 更新 links 中的 dst_id：conv-26_D1_3 → tmp-event:conv-26_D1_3
    updated_links = []
    for link in original_links:
        dst_id = link.get("dst_id", "")
        # 如果是 Event ID 格式，添加 tmp-event: 前缀
        if "_D" in dst_id and not dst_id.startswith("tmp-"):
            link = {**link, "dst_id": f"tmp-event:{dst_id}"}
        updated_links.append(link)
    
    # 添加 Summary 的 REFERENCES links（Summary → Events）
    for summary in summaries:
        sample_id = summary["metadata"]["source_sample_id"]
        for turn_id in summary["metadata"].get("source_turn_ids", [])[:10]:
            updated_links.append({
                "src_id": summary["id"],
                "dst_id": f"tmp-event:{turn_id}",
                "rel_type": "REFERENCES",
                "weight": 1.0,
            })
    
    print(f"  Total links: {len(updated_links)}")
    
    # 7. 保存
    print("\n💾 Saving...")
    save_jsonl(all_entries, output_dir / "all_entries.jsonl")
    save_jsonl(updated_links, output_dir / "all_links.jsonl")
    
    # 复制 queries
    import shutil
    queries_src = base_dir / "text_fact_pipeline/import_ready/queries_conv26.jsonl"
    if queries_src.exists():
        shutil.copy(queries_src, output_dir / "queries_conv26.jsonl")
    
    print(f"\n✅ Done! Output in {output_dir}")
    print(f"  - all_entries.jsonl: {len(all_entries)} entries")
    print(f"  - all_links.jsonl: {len(updated_links)} links")


if __name__ == "__main__":
    main()
