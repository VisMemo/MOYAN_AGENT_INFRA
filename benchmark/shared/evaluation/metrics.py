from __future__ import annotations

from collections import defaultdict
from typing import Any, Dict, Iterable, List, Tuple

try:
    from benchmark.shared.adapters.base import Query
except ModuleNotFoundError:
    from shared.adapters.base import Query


def _normalize_text(text: str | None) -> str:
    if not text:
        return ""
    return " ".join(text.lower().strip().split())


def _precision_recall_f1(pred_tokens: List[str], gold_tokens: List[str]) -> Tuple[float, float, float]:
    if not gold_tokens:
        return (1.0, 1.0, 1.0) if not pred_tokens else (0.0, 0.0, 0.0)
    common = set(pred_tokens) & set(gold_tokens)
    precision = len(common) / len(pred_tokens) if pred_tokens else 0.0
    recall = len(common) / len(gold_tokens)
    f1 = 0.0 if precision + recall == 0 else 2 * precision * recall / (precision + recall)
    return precision, recall, f1


def _collect_retrieved_ids(retrieval: Dict[str, Any], answer: Dict[str, Any]) -> List[str]:
    """Build evidence-hit pool for recall/precision matching.

    Pool includes:
    - retrieval.candidates[*].event_id
    - answer.evidence[*]
    - answer.evidence_details[*].event_id / tkg_event_id
    - answer.evidence_details[*].tkg_explain.utterances[*] related ids
    """
    out: List[str] = []
    seen: set[str] = set()

    def _add(v: Any) -> None:
        s = str(v or "").strip()
        if s and s not in seen:
            seen.add(s)
            out.append(s)

    # Base retrieval candidates
    for candidate in retrieval.get("candidates", []) if isinstance(retrieval, dict) else []:
        if isinstance(candidate, dict):
            _add(candidate.get("event_id"))

    if not isinstance(answer, dict):
        return out

    # API-level evidence ids
    for ev in answer.get("evidence") or []:
        _add(ev)

    # Rich evidence details + tkg_explain utterance chain
    details = answer.get("evidence_details") or []
    if isinstance(details, list):
        for d in details:
            if not isinstance(d, dict):
                continue
            _add(d.get("event_id"))
            _add(d.get("tkg_event_id"))
            ex = d.get("tkg_explain")
            if not isinstance(ex, dict):
                continue
            utterances = ex.get("utterances") or []
            if not isinstance(utterances, list):
                continue
            for utt in utterances:
                if not isinstance(utt, dict):
                    continue
                for key in ("id", "event_id", "tkg_event_id", "entry_id", "utterance_id"):
                    _add(utt.get(key))
                md = utt.get("metadata")
                if isinstance(md, dict):
                    for key in ("event_id", "tkg_event_id", "entry_id", "tkg_utterance_id"):
                        _add(md.get(key))
                    ev_ids = md.get("tkg_event_ids")
                    if isinstance(ev_ids, list):
                        for ev_id in ev_ids:
                            _add(ev_id)

    return out


def compute_metrics(query: Query, retrieval: Dict[str, Any], answer: Dict[str, Any]) -> Dict[str, float]:
    """Compute lightweight offline metrics to avoid external LLM calls.

    Supported metrics:
    - exact_match: predicted answer matches expected_answer (case-insensitive)
    - f1: token-level F1 between predicted answer and expected_answer
    - support_recall: fraction of gold evidence retrieved in candidates
    - has_answer: 1 if adapter returns non-empty answer
    """

    metrics: Dict[str, float] = {}
    metadata = query.metadata or {}
    
    # 获取 expected_answer（支持多种位置）
    expected_answer = None
    if isinstance(metadata, dict):
        expected_answer = (
            metadata.get("expected_answer") or 
            metadata.get("answer") or 
            metadata.get("ground_truth")
        )

    predicted_answer = answer.get("answer") if isinstance(answer, dict) else None
    normalized_pred = _normalize_text(str(predicted_answer) if predicted_answer is not None else "")
    normalized_gold = _normalize_text(str(expected_answer) if expected_answer is not None else "")

    if normalized_gold:
        metrics["exact_match"] = 1.0 if normalized_pred == normalized_gold else 0.0
        precision, recall, f1 = _precision_recall_f1(
            normalized_pred.split(), normalized_gold.split()
        )
        metrics["f1"] = f1
        metrics["precision"] = precision
        metrics["recall"] = recall
    # has_answer: 只有当回答非空且不是"信息不足"类回答时才算 1.0
    insufficient_patterns = [
        "insufficient information",
        "no relevant information",
        "cannot answer",
        "unable to answer",
        "no evidence",
        "don't have enough",
        "do not have enough",
        "cannot provide",
        "unable to provide",
        "cannot determine",
        "unable to determine",
    ]
    is_insufficient = any(p in normalized_pred for p in insufficient_patterns)
    metrics["has_answer"] = 1.0 if (normalized_pred and not is_insufficient) else 0.0
    
    # retrieval_success: 检索是否返回了非空结果
    candidates = retrieval.get("candidates", []) if isinstance(retrieval, dict) else []
    metrics["retrieval_success"] = 1.0 if len(candidates) > 0 else 0.0
    metrics["candidates_count"] = float(len(candidates))

    # 计算 evidence 召回率
    # 支持多种格式: gold_event_ids, evidence (LoCoMo 格式如 "D1:3")
    gold_evidence = []
    if isinstance(metadata, dict):
        gold_evidence = metadata.get("gold_event_ids") or metadata.get("evidence") or metadata.get("evidence_ids") or []
    
    if gold_evidence:
        retrieved_ids = _collect_retrieved_ids(retrieval, answer)
        
        # LoCoMo evidence 格式匹配: 
        # - 直接匹配: "D1:3" == "D1:3"
        # - 模糊匹配: "D1:3" 在 "sample_X_session_Y_D1_3" 中
        hits = 0
        for ev in gold_evidence:
            ev_str = str(ev)
            ev_normalized = ev_str.replace(":", "_")
            for rid in retrieved_ids:
                if not rid:
                    continue
                rid_str = str(rid)
                # 直接匹配（如 D1:3 == D1:3）或包含匹配（如 D1_3 in sample_0_session_1_D1_3）
                if ev_str == rid_str or ev_normalized == rid_str or ev_str in rid_str or ev_normalized in rid_str:
                    hits += 1
                    break
        metrics["support_recall"] = hits / len(gold_evidence)
        
        # Evidence Precision: 检索到的候选中有多少命中了 gold evidence
        # 这是 evidence-level 的精度指标，比 token-level 更合理
        if retrieved_ids:
            metrics["evidence_precision"] = hits / len(retrieved_ids)
        else:
            metrics["evidence_precision"] = 0.0
        
        # 同时记录原始数值，便于诊断
        metrics["evidence_hits"] = float(hits)
        metrics["evidence_expected"] = float(len(gold_evidence))

    return metrics


def aggregate_metrics(records: Iterable[Dict[str, float]]) -> Dict[str, float]:
    aggregates: Dict[str, float] = {}
    buckets: Dict[str, List[float]] = defaultdict(list)
    for record in records:
        for key, value in record.items():
            buckets[key].append(value)
    for key, values in buckets.items():
        aggregates[key] = sum(values) / len(values) if values else 0.0
    return aggregates
