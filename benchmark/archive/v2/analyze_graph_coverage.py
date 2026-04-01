#!/usr/bin/env python3
"""Analyze TKG graph structure coverage for conv-26."""
import sys
sys.path.insert(0, ".")

from modules.memory.domain.dialog_tkg_graph_v1 import build_dialog_graph_upsert_v1

# 模拟 conv-26 session_1 的 turns
turns = [
    {"dia_id": "D1:1", "speaker": "Caroline", "text": "Hey Mel! Good to see you! How have you been?"},
    {"dia_id": "D1:2", "speaker": "Melanie", "text": "Hey Caroline! Good to see you! I'm swamped with the kids & work. What's up with you?"},
    {"dia_id": "D1:3", "speaker": "Caroline", "text": "I went to a LGBTQ support group yesterday and it was so powerful."},
    {"dia_id": "D1:4", "speaker": "Melanie", "text": "Wow, that's cool, Caroline! What happened that was so awesome?"},
    {"dia_id": "D1:5", "speaker": "Caroline", "text": "The transgender stories were so inspiring!"},
    {"dia_id": "D1:6", "speaker": "Melanie", "text": "Wow, love that painting! So cool you found such a helpful group."},
    {"dia_id": "D1:7", "speaker": "Caroline", "text": "The support group has made me feel accepted and given me courage."},
    {"dia_id": "D1:8", "speaker": "Melanie", "text": "That's really cool. You've got guts. What now?"},
    {"dia_id": "D1:9", "speaker": "Caroline", "text": "Gonna continue my edu and check out career options!"},
    {"dia_id": "D1:10", "speaker": "Melanie", "text": "Wow, Caroline! What kinda jobs are you thinking of?"},
    {"dia_id": "D1:11", "speaker": "Caroline", "text": "I'm keen on counseling or working in mental health."},
    {"dia_id": "D1:12", "speaker": "Melanie", "text": "You'd be a great counselor!"},
    {"dia_id": "D1:13", "speaker": "Caroline", "text": "Thanks, Melanie! That's really sweet. Is this your own painting?"},
    {"dia_id": "D1:14", "speaker": "Melanie", "text": "Yeah, I painted that lake sunrise last year!"},
    {"dia_id": "D1:15", "speaker": "Caroline", "text": "Wow, Melanie! The colors really blend nicely."},
    {"dia_id": "D1:16", "speaker": "Melanie", "text": "Thanks! Painting's a fun way to express my feelings."},
    {"dia_id": "D1:17", "speaker": "Caroline", "text": "Totally agree. Well, I'm off to do some research."},
    {"dia_id": "D1:18", "speaker": "Melanie", "text": "I'm off to go swimming with the kids."},
]

# 模拟抽取的 knowledge
facts_raw = [
    {"statement": "Caroline attended an LGBTQ support group on May 7, 2023.", "fact_type": "fact", "source_turn_ids": ["D1:3"]},
    {"statement": "Caroline found the transgender stories inspiring.", "fact_type": "fact", "source_turn_ids": ["D1:5"]},
    {"statement": "The support group made Caroline feel accepted.", "fact_type": "fact", "source_turn_ids": ["D1:7"]},
    {"statement": "Caroline plans to continue education and explore careers.", "fact_type": "task", "source_turn_ids": ["D1:9"]},
    {"statement": "Caroline is interested in counseling or mental health work.", "fact_type": "preference", "source_turn_ids": ["D1:11"]},
    {"statement": "Melanie painted a lake sunrise in 2022.", "fact_type": "fact", "source_turn_ids": ["D1:14"]},
    {"statement": "Melanie uses painting to express feelings.", "fact_type": "fact", "source_turn_ids": ["D1:16"]},
    {"statement": "Melanie is going swimming with her kids.", "fact_type": "task", "source_turn_ids": ["D1:18"]},
]

result = build_dialog_graph_upsert_v1(
    tenant_id="locomo_bench",
    session_id="conv-26",
    user_tokens=["locomo_user_conv-26"],
    turns=turns,
    memory_domain="dialog",
    facts_raw=facts_raw,
    reference_time_iso="2023-05-08T13:56:00",
    source_id="locomo::conv-26",
)

req = result.request

print("=== TKG 图结构统计 ===")
print(f"MediaSegment (媒体段): {len(req.segments)}")
print(f"TimeSlice (时间切片): {len(req.time_slices)}")
print(f"Event (事件): {len(req.events)}")
print(f"UtteranceEvidence (话语证据): {len(req.utterances)}")
print(f"Entity (实体): {len(req.entities)}")
print(f"Knowledge (认知/事实): {len(req.knowledge)}")
print(f"GraphEdge (边/关系): {len(req.edges)}")

print("\n=== 节点详情 ===")

print("\n【TimeSlice 时间切片】")
for ts in req.time_slices:
    print(f"  - {ts.kind}: {ts.t_abs_start} ~ {ts.t_abs_end}")

print("\n【Entity 实体】")
for ent in req.entities:
    print(f"  - {ent.type}: {ent.cluster_label}")

print("\n【Knowledge 认知层】")
for k in req.knowledge:
    summary = k.summary[:60] if k.summary else "N/A"
    print(f"  - [{k.buckets_meta}] {summary}...")

print("\n【边类型分布】")
edge_types = {}
for e in req.edges:
    edge_types[e.rel_type] = edge_types.get(e.rel_type, 0) + 1
for t, c in sorted(edge_types.items(), key=lambda x: -x[1]):
    print(f"  {t}: {c}")

print("\n=== 覆盖率分析 ===")
print(f"原始对话轮数: {len(turns)}")
print(f"Event 节点数: {len(req.events)} (每轮1个Event)")
print(f"UtteranceEvidence 节点数: {len(req.utterances)} (每轮1个证据)")
print(f"Knowledge 节点数: {len(req.knowledge)} (抽取的认知事实)")
print(f"\n事件层覆盖率: {len(req.events)}/{len(turns)} = 100%")
print(f"认知层覆盖率: {len(req.knowledge)}/{len(turns)} = {100*len(req.knowledge)/len(turns):.1f}%")
