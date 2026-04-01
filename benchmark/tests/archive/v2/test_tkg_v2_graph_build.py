from __future__ import annotations

from benchmark.archive.v2.step3_build_tkg_graph import build_tkg_graph_and_index_rows


def test_v2_builds_tkg_graph_and_utterance_index_rows() -> None:
    events_raw = [
        {
            "kind": "timeslice",
            "id": "conv-1_session_1_ts",
            "tenant_id": "locomo_bench",
            "user_id": "locomo_user_conv-1",
            "label": "conv-1 Session 1",
            "start_iso": "2023-05-08T14:00:00",
            "end_iso": "2023-05-08T14:02:00",
        },
        {
            "kind": "event",
            "id": "conv-1_D1_1",
            "tenant_id": "locomo_bench",
            "user_id": "locomo_user_conv-1",
            "text": "Hello",
            "timestamp_iso": "2023-05-08T14:00:00",
            "timeslice": "conv-1_session_1_ts",
            "metadata": {"dia_id": "D1:1", "turn": 1, "speaker": "Alice", "sample_id": "conv-1"},
        },
        {
            "kind": "event",
            "id": "conv-1_D1_2",
            "tenant_id": "locomo_bench",
            "user_id": "locomo_user_conv-1",
            "text": "Hi",
            "timestamp_iso": "2023-05-08T14:01:00",
            "timeslice": "conv-1_session_1_ts",
            "metadata": {"dia_id": "D1:2", "turn": 2, "speaker": "Bob", "sample_id": "conv-1"},
        },
    ]
    knowledge_raw = [
        {
            "sample_id": "conv-1",
            "sessions": [1],
            "knowledge": [
                {
                    "statement": "Alice greeted Bob on May 8, 2023.",
                    "fact_type": "fact",
                    "speaker": "Alice",
                    "importance": "low",
                    "status": "n/a",
                    "scope": "permanent",
                    "source_turn_ids": ["D1:1"],
                    "mentions": ["Alice", "Bob"],
                    "temporal_grounding": [],
                }
            ],
        }
    ]

    graphs, idx_entries = build_tkg_graph_and_index_rows(
        events_raw=events_raw,
        knowledge_raw=knowledge_raw,
        tenant="locomo_bench",
        user_prefix="locomo_user",
        memory_domain="dialog",
        source_id="locomo_dialog",
    )

    assert len(graphs) == 1
    g0 = graphs[0]
    # Step1 原始 turn 在 TKG request 里落到 utterances；events 只承载抽象事件节点。
    assert len(g0.get("events") or []) == 0
    assert len(g0.get("utterances") or []) == 2
    assert len(g0.get("knowledge") or []) == 1

    # Utterance index entries should be generated for each turn.
    assert len(idx_entries) == 2
    assert all((e.get("metadata") or {}).get("source") == "tkg_dialog_utterance_index_v1" for e in idx_entries)
