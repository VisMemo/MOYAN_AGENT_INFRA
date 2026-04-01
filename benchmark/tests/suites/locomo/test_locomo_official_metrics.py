from __future__ import annotations

from benchmark.suites.locomo.official_metrics import compute_context_recall, score_prediction


def test_official_single_hop_f1_matches_short_phrase() -> None:
    score = score_prediction(category=4, prediction="7 May", ground_truth="May 7")
    assert score == 1.0


def test_official_multi_hop_uses_partial_multi_answer_f1() -> None:
    score = score_prediction(category=1, prediction="Paris", ground_truth="Paris, London")
    assert score == 0.5


def test_official_category5_uses_not_mentioned_rule() -> None:
    score = score_prediction(category=5, prediction="Not mentioned in the conversation", ground_truth="Anything")
    assert score == 1.0


def test_official_context_recall_uses_exact_dialog_ids() -> None:
    recall = compute_context_recall(["D1:3", "D2:1"], ["D2:1", "D9:9"])
    assert recall == 0.5


def test_official_context_recall_defaults_to_one_without_gold_evidence() -> None:
    recall = compute_context_recall([], ["D2:1"])
    assert recall == 1.0
