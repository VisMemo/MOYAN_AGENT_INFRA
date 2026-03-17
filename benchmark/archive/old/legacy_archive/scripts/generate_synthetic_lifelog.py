"""
生成可控的 Lifelog 合成数据，用于 L3-L5 推理/否定/多跳测试。
特点：
- 全由代码生成，Ground Truth 确定性，可重复。
- 生成事件（含时间）与对应查询/答案/证据。

用法示例：
  python benchmark/scripts/generate_synthetic_lifelog.py \
    --out-events benchmark/datasets/lifelog_bench_v1/events_synth.jsonl \
    --out-queries benchmark/datasets/lifelog_bench_v1/queries_synth.jsonl
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Dict, List, Tuple


def build_scenario() -> Tuple[List[Dict], List[Dict]]:
    events: List[Dict] = []
    queries: List[Dict] = []

    # 场景：三天的生活片段，包含否定、对比、多跳
    day0 = 1_700_000_000
    def evt(eid: str, ts: int, text: str, participants: List[str], location: str) -> Dict:
        return {
            "event_id": eid,
            "timestamp": ts,
            "timestamp_iso": "",
            "text": text,
            "participants": participants,
            "relations": [],
            "states": {"location": location},
            "tenant_id": "lifelog_bench_v1",
            "user_id": "synth_user",
            "source": "synth",
        }

    events.extend(
        [
            evt("s1_d1_e1", day0, "周一整天在家，没有出门。", ["me"], "home"),
            evt("s1_d2_e1", day0 + 86400, "周二早上去公园跑步。", ["me"], "park"),
            evt("s1_d2_e2", day0 + 86400 + 3600, "跑步后去咖啡馆喝咖啡。", ["me"], "cafe"),
            evt("s1_d3_e1", day0 + 2 * 86400, "周三下午和 Alice 一起看电影。", ["me", "alice"], "cinema"),
        ]
    )

    # 查询与答案
    queries.extend(
        [
            {
                "id": "q_synth_l5_neg",
                "text": "哪一天我没有出门？",
                "task": "L5",
                "metadata": {"expected_answer": "周一", "gold_event_ids": ["s1_d1_e1"], "source": "synth"},
                "filters": {"user_id": ["synth_user"]},
            },
            {
                "id": "q_synth_l3_multi",
                "text": "跑步之后我做了什么？",
                "task": "L3",
                "metadata": {"expected_answer": "去咖啡馆喝咖啡", "gold_event_ids": ["s1_d2_e2"], "source": "synth"},
                "filters": {"user_id": ["synth_user"]},
            },
            {
                "id": "q_synth_l4_compare",
                "text": "周三和谁一起看电影？",
                "task": "L4",
                "metadata": {"expected_answer": "Alice", "gold_event_ids": ["s1_d3_e1"], "source": "synth"},
                "filters": {"user_id": ["synth_user"]},
            },
        ]
    )

    return events, queries


def write_jsonl(path: Path, rows: List[Dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w") as f:
        for row in rows:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")


def main() -> None:
    parser = argparse.ArgumentParser(description="Generate synthetic lifelog data for L3-L5 reasoning tests")
    parser.add_argument("--out-events", required=True, help="输出事件 jsonl 路径")
    parser.add_argument("--out-queries", required=True, help="输出查询 jsonl 路径")
    args = parser.parse_args()

    events, queries = build_scenario()
    write_jsonl(Path(args.out_events), events)
    write_jsonl(Path(args.out_queries), queries)
    print(f"[done] events={len(events)} queries={len(queries)} written.")


if __name__ == "__main__":
    main()
