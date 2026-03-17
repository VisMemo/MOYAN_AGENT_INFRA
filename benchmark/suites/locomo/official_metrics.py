from __future__ import annotations

from collections import Counter, defaultdict
from typing import Any, Dict, List, Optional
import string
import unicodedata

try:
    import regex as _re
except Exception:  # pragma: no cover - fallback only
    import re as _re  # type: ignore[no-redef]

try:
    from nltk.stem import PorterStemmer
except Exception:  # pragma: no cover - fallback only
    PorterStemmer = None  # type: ignore[assignment]


class _IdentityStemmer:
    def stem(self, value: str) -> str:
        return value


_PS = PorterStemmer() if PorterStemmer is not None else _IdentityStemmer()
CATEGORY_ORDER = [4, 1, 2, 3, 5]
CATEGORY_LABELS = {
    1: "multi_hop",
    2: "temporal",
    3: "open_domain",
    4: "single_hop",
    5: "adversarial",
}


def normalize_answer(text: str) -> str:
    value = str(text or "").replace(",", "")

    def remove_articles(s: str) -> str:
        return _re.sub(r"\b(a|an|the|and)\b", " ", s)

    def white_space_fix(s: str) -> str:
        return " ".join(s.split())

    def remove_punc(s: str) -> str:
        exclude = set(string.punctuation)
        return "".join(ch for ch in s if ch not in exclude)

    return white_space_fix(remove_articles(remove_punc(value.lower())))


def exact_match_score(prediction: str, ground_truth: str) -> float:
    pred = normalize_answer(prediction)
    gold = normalize_answer(ground_truth)
    return 1.0 if set(pred.split()) == set(gold.split()) else 0.0


def f1_score(prediction: str, ground_truth: str) -> float:
    pred_tokens = [_PS.stem(w) for w in normalize_answer(prediction).split()]
    gold_tokens = [_PS.stem(w) for w in normalize_answer(ground_truth).split()]
    common = Counter(pred_tokens) & Counter(gold_tokens)
    num_same = sum(common.values())
    if num_same == 0:
        return 0.0
    precision = float(num_same) / len(pred_tokens)
    recall = float(num_same) / len(gold_tokens)
    return (2 * precision * recall) / (precision + recall)


def multi_answer_f1(prediction: str, ground_truth: str) -> float:
    predictions = [part.strip() for part in str(prediction or "").split(",")]
    ground_truths = [part.strip() for part in str(ground_truth or "").split(",")]
    if not ground_truths:
        return 0.0
    return sum(max(f1_score(pred, gold) for pred in predictions) for gold in ground_truths) / len(ground_truths)


def score_prediction(*, category: int, prediction: str, ground_truth: str) -> float:
    output = str(prediction or "")
    answer = str(ground_truth or "")
    if category == 3:
        answer = answer.split(";")[0].strip()
    if category in {2, 3, 4}:
        return f1_score(output, answer)
    if category == 1:
        return multi_answer_f1(output, answer)
    if category == 5:
        lower = output.lower()
        return 1.0 if ("no information available" in lower or "not mentioned" in lower) else 0.0
    raise ValueError(f"unsupported LoCoMo category: {category}")


def compute_context_recall(gold_evidence: List[str], retrieved_context_ids: List[str]) -> Optional[float]:
    gold = [str(item or "").strip() for item in gold_evidence if str(item or "").strip()]
    retrieved = {str(item or "").strip() for item in retrieved_context_ids if str(item or "").strip()}
    if not gold:
        return 1.0
    hits = sum(1 for ev in gold if ev in retrieved)
    return float(hits) / len(gold)


def aggregate_rows(rows: List[Dict[str, Any]]) -> Dict[str, Any]:
    score_sum = 0.0
    score_count = 0
    recall_sum = 0.0
    recall_count = 0

    by_category_scores: Dict[int, float] = defaultdict(float)
    by_category_counts: Dict[int, int] = defaultdict(int)
    by_category_recall_sum: Dict[int, float] = defaultdict(float)
    by_category_recall_count: Dict[int, int] = defaultdict(int)

    for row in rows:
        category = int(row.get("official_category") or 0)
        if category not in CATEGORY_LABELS:
            continue
        score = row.get("official_f1")
        if score is not None:
            value = float(score)
            score_sum += value
            score_count += 1
            by_category_scores[category] += value
            by_category_counts[category] += 1
        recall = row.get("official_recall")
        if recall is not None:
            recall_value = float(recall)
            recall_sum += recall_value
            recall_count += 1
            by_category_recall_sum[category] += recall_value
            by_category_recall_count[category] += 1

    by_category: Dict[str, Any] = {}
    for category in CATEGORY_ORDER:
        count = int(by_category_counts.get(category) or 0)
        recall_count_cat = int(by_category_recall_count.get(category) or 0)
        by_category[str(category)] = {
            "label": CATEGORY_LABELS[category],
            "count": count,
            "f1": (by_category_scores[category] / count) if count else None,
            "recall": (by_category_recall_sum[category] / recall_count_cat) if recall_count_cat else None,
        }

    return {
        "overall_f1": (score_sum / score_count) if score_count else None,
        "overall_recall": (recall_sum / recall_count) if recall_count else None,
        "scored_queries": score_count,
        "by_category": by_category,
    }
