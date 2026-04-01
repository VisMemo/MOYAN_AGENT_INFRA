"""Evaluation utilities for benchmark runner."""

from .metrics import aggregate_metrics, compute_metrics
from .llm_judge import LLMJudge, JudgeConfig, JudgeScore, create_judge_from_env
from .published_scores import (
    ALL_PUBLISHED_SCORES,
    get_comparison_table,
    get_locomo_jscore_comparison,
    get_dmr_accuracy_comparison,
    BenchmarkScore,
    SystemScores,
)

__all__ = [
    # Offline metrics
    "aggregate_metrics",
    "compute_metrics",
    # LLM-as-Judge
    "LLMJudge",
    "JudgeConfig",
    "JudgeScore",
    "create_judge_from_env",
    # Published competitor scores
    "ALL_PUBLISHED_SCORES",
    "get_comparison_table",
    "get_locomo_jscore_comparison",
    "get_dmr_accuracy_comparison",
    "BenchmarkScore",
    "SystemScores",
]
