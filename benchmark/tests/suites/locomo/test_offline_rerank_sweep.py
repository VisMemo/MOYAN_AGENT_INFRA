from __future__ import annotations

import importlib.util
import json
from pathlib import Path
import sys


SCRIPT_PATH = Path(__file__).resolve().parents[4] / "modules" / "memory" / "config" / "parameter_optimization" / "scripts" / "offline_rerank_sweep.py"


def _load_module():
    spec = importlib.util.spec_from_file_location("offline_rerank_sweep", SCRIPT_PATH)
    assert spec is not None
    assert spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


def _write_results(path: Path) -> None:
    rows = [
        {
            "sample_id": "conv-26",
            "query_id": "conv-26_q0",
            "question": "who matters",
            "gold_evidence_ids": ["conv-26_D1_2"],
            "debug": {
                "candidate_details": [
                    {
                        "candidate_id": "a",
                        "evaluation_event_ids": ["conv-26_D1_1"],
                        "route_ranks": {"event_vec_rank": 1, "vec_rank": None, "knowledge_rank": None, "entity_rank": None, "time_rank": None},
                        "route_scores": {"event_vec": 0.4, "vec": 0.0, "knowledge": 0.0, "entity": 0.0, "time": 0.0},
                        "match_fidelity_score": 0.0,
                        "recency_score": 0.0,
                        "graph_signal": 0.0,
                        "base_rank": 1,
                        "final_rank": 1,
                        "in_final_topk": True,
                    },
                    {
                        "candidate_id": "b",
                        "evaluation_event_ids": ["conv-26_D1_2"],
                        "route_ranks": {"event_vec_rank": 2, "vec_rank": None, "knowledge_rank": None, "entity_rank": None, "time_rank": None},
                        "route_scores": {"event_vec": 0.9, "vec": 0.0, "knowledge": 0.0, "entity": 0.0, "time": 0.0},
                        "match_fidelity_score": 0.0,
                        "recency_score": 0.0,
                        "graph_signal": 0.0,
                        "base_rank": 2,
                        "final_rank": 2,
                        "in_final_topk": False,
                    },
                ]
            },
        }
    ]
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def test_score_blend_can_flip_winner(tmp_path: Path) -> None:
    mod = _load_module()
    results_path = tmp_path / "results.jsonl"
    _write_results(results_path)
    queries = mod.load_query_records(results_path)

    pure_rank = {
        "rrf_k": 90,
        "topk": 1,
        "score_blend_alpha": 1.0,
        "w_event_vec": 1.0,
        "w_vec": 0.0,
        "w_knowledge": 0.0,
        "w_entity": 0.0,
        "w_time": 0.0,
        "w_match": 0.0,
        "w_recency": 0.0,
        "w_signal": 0.0,
    }
    score_blend = dict(pure_rank)
    score_blend["score_blend_alpha"] = 0.0

    pure_metrics, pure_queries = mod.evaluate_config(queries, pure_rank)
    blend_metrics, blend_queries = mod.evaluate_config(queries, score_blend)

    assert pure_metrics["gold_hit_at_topk"] == 0.0
    assert blend_metrics["gold_hit_at_topk"] == 1.0
    assert pure_queries[0].selected_event_ids == ("conv-26_D1_1",)
    assert blend_queries[0].selected_event_ids == ("conv-26_D1_2",)


def test_top_heavy_metrics_prefer_earlier_gold_even_when_support_matches(tmp_path: Path) -> None:
    mod = _load_module()
    results_path = tmp_path / "results.jsonl"
    _write_results(results_path)
    queries = mod.load_query_records(results_path)

    pure_rank = {
        "rrf_k": 90,
        "topk": 2,
        "score_blend_alpha": 1.0,
        "w_event_vec": 1.0,
        "w_vec": 0.0,
        "w_knowledge": 0.0,
        "w_entity": 0.0,
        "w_time": 0.0,
        "w_match": 0.0,
        "w_recency": 0.0,
        "w_signal": 0.0,
    }
    score_blend = dict(pure_rank)
    score_blend["score_blend_alpha"] = 0.0

    pure_metrics, _ = mod.evaluate_config(queries, pure_rank)
    blend_metrics, _ = mod.evaluate_config(queries, score_blend)

    assert pure_metrics["support_recall"] == 1.0
    assert blend_metrics["support_recall"] == 1.0
    assert blend_metrics["weighted_support_recall_at_topk"] > pure_metrics["weighted_support_recall_at_topk"]
    assert blend_metrics["ndcg_at_topk"] > pure_metrics["ndcg_at_topk"]


def test_recorded_ranking_uses_in_final_topk(tmp_path: Path) -> None:
    mod = _load_module()
    results_path = tmp_path / "results.jsonl"
    _write_results(results_path)
    queries = mod.load_query_records(results_path)
    metrics, _ = mod.evaluate_recorded_ranking(queries, topk=1)
    assert metrics["gold_hit_at_topk"] == 0.0
    assert metrics["support_recall"] == 0.0
    assert metrics["weighted_support_recall_at_topk"] == 0.0
    assert metrics["ndcg_at_topk"] == 0.0


def test_expand_configs_uses_baseline_defaults() -> None:
    mod = _load_module()
    search_space = {
        "baseline": {
            "rrf_k": 90,
            "topk": 20,
            "score_blend_alpha": 1.0,
            "w_event_vec": 0.6,
            "w_vec": 0.6,
            "w_knowledge": 0.6,
            "w_entity": 0.3,
            "w_time": 0.3,
            "w_match": 1.0,
            "w_recency": 0.35,
            "w_signal": 0.0,
        },
        "presets": {
            "tiny": {
                "grid": {
                    "rrf_k": [45, 90],
                    "w_recency": [0.0, 0.35],
                }
            }
        },
    }
    configs = mod.expand_configs(search_space, preset_name="tiny")
    assert len(configs) == 4
    assert configs[0]["w_event_vec"] == 0.6
    assert configs[-1]["w_recency"] == 0.35
