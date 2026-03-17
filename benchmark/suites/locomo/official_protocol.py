from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional

PROMPT_STYLE_OMNIMEMORY = "omnimemory"
PROMPT_STYLE_MOYAN = "moyan"
PROMPT_STYLE_MEMOS = "memos"
PROMPT_STYLE_EVER_MEMOS = "ever_memos"

_PROMPTS_DIR = Path(__file__).resolve().parent / "prompts"
OMNIMEMORY_SYSTEM_PROMPT = (_PROMPTS_DIR / "qa" / "omnimemory" / "system.txt").read_text(encoding="utf-8").strip()
OMNIMEMORY_USER_PROMPT_TEMPLATE = (_PROMPTS_DIR / "qa" / "omnimemory" / "user.txt").read_text(encoding="utf-8").strip()
MEMOS_SHORT_ANSWER_PROMPT = (_PROMPTS_DIR / "qa" / "memos" / "short_answer.txt").read_text(encoding="utf-8").strip()
EVER_MEMOS_ANSWER_PROMPT = (_PROMPTS_DIR / "qa" / "ever_memos" / "structured_cot.txt").read_text(encoding="utf-8").strip()

@dataclass(frozen=True)
class OfficialPrompt:
    system_prompt: str
    user_prompt: str
    normalized_question: str
    answer_key: Optional[Dict[str, str]]
    context: str

def _source_label(source: str) -> str:
    raw = str(source or "").strip()
    if raw == "fact_search":
        return "Fact memory"
    if raw == "reference_trace":
        return "Reference trace"
    if raw == "E_vec":
        return "Original dialogue"
    if raw == "E_event_vec":
        return "Event summary"
    if raw == "K_vec":
        return "Knowledge memory"
    return raw or "Context"


def _render_flat_evidence(item: Dict[str, Any], *, idx: int) -> str:
    ts = str(item.get("timestamp") or "").strip()
    source = str(item.get("source") or "context").strip()
    source_label = _source_label(source)
    text = str(item.get("text") or "").strip()
    if ts:
        return f"[{idx}] {ts} ({source_label}): {text}"
    return f"[{idx}] ({source_label}): {text}"


def build_context_from_evidence(evidence_details: List[Dict[str, Any]], limit: int = 20) -> str:
    blocks = [
        _render_flat_evidence(item, idx=idx)
        for idx, item in enumerate(list(evidence_details or [])[: max(1, int(limit))], 1)
        if str(item.get("text") or "").strip()
    ]
    if not blocks:
        return "No information available in retrieved context."
    return "\n\n".join(blocks)


def _question_for_category(question: str, ground_truth: str, category: int, query_id: str) -> tuple[str, Optional[Dict[str, str]]]:
    q = str(question or "").strip()
    return q, None


def canonical_prompt_style(style: str) -> str:
    raw = str(style or "").strip().lower()
    if raw in {"", PROMPT_STYLE_MOYAN, PROMPT_STYLE_OMNIMEMORY}:
        return PROMPT_STYLE_OMNIMEMORY
    if raw == PROMPT_STYLE_MEMOS:
        return PROMPT_STYLE_MEMOS
    if raw == PROMPT_STYLE_EVER_MEMOS:
        return PROMPT_STYLE_EVER_MEMOS
    return PROMPT_STYLE_OMNIMEMORY


def _build_moyan_evidence_block(evidence: List[Dict[str, Any]]) -> str:
    return build_context_from_evidence(list(evidence or []), limit=30)


def _build_moyan_prompt(*, question: str, category: int, evidence: List[Dict[str, Any]]) -> tuple[str, str]:
    evidence_block = _build_moyan_evidence_block(evidence)
    if not evidence_block:
        evidence_block = "No evidence was retrieved."
    system_prompt = OMNIMEMORY_SYSTEM_PROMPT
    user_prompt = OMNIMEMORY_USER_PROMPT_TEMPLATE.format(
        question=question,
        task=f"L{int(category)}",
        evidence_block=evidence_block,
    )
    return system_prompt, user_prompt


def build_official_prompt(
    *,
    query_id: str,
    question: str,
    ground_truth: str,
    category: int,
    evidence_details: List[Dict[str, Any]],
    evidence_limit: int = 20,
    prompt_style: str = PROMPT_STYLE_MOYAN,
) -> OfficialPrompt:
    normalized_question, answer_key = _question_for_category(
        question=question,
        ground_truth=ground_truth,
        category=int(category),
        query_id=query_id,
    )
    selected_evidence = list(evidence_details or [])[: max(1, int(evidence_limit))]
    context = build_context_from_evidence(selected_evidence, limit=evidence_limit)
    style = canonical_prompt_style(prompt_style)
    if style == PROMPT_STYLE_MEMOS:
        system_prompt = ""
        user_prompt = MEMOS_SHORT_ANSWER_PROMPT.format(context=context, question=normalized_question)
    elif style == PROMPT_STYLE_EVER_MEMOS:
        system_prompt = ""
        user_prompt = EVER_MEMOS_ANSWER_PROMPT.format(context=context, question=normalized_question)
    else:
        system_prompt, user_prompt = _build_moyan_prompt(
            question=normalized_question,
            category=int(category),
            evidence=selected_evidence,
        )
    return OfficialPrompt(
        system_prompt=system_prompt,
        user_prompt=user_prompt,
        normalized_question=normalized_question,
        answer_key=answer_key,
        context=context,
    )


def postprocess_prediction(prediction: str, *, category: int, answer_key: Optional[Dict[str, str]] = None) -> str:
    raw = str(prediction or "").strip()
    return raw.replace("(a)", "").replace("(b)", "").strip()
