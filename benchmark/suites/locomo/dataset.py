from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
import json
import re
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from modules.memory.domain.dialog_text_pipeline_v1 import parse_datetime as _parse_datetime


@dataclass(frozen=True)
class LocomoQuestion:
    query_id: str
    text: str
    ground_truth: str
    category: int
    task: str
    evidence_refs: List[str]
    evidence_ids: List[str]


def load_locomo_items(path: Path) -> List[Dict[str, Any]]:
    items = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(items, list):
        raise ValueError("locomo10.json must be a list")
    return [it for it in items if isinstance(it, dict)]


def discover_sample_ids(path: Path) -> List[str]:
    return [str(it.get("sample_id") or "").strip() for it in load_locomo_items(path) if str(it.get("sample_id") or "").strip()]


def load_locomo_sample(path: Path, sample_id: str) -> Dict[str, Any]:
    for item in load_locomo_items(path):
        if str(item.get("sample_id") or "").strip() == sample_id:
            return item
    raise ValueError(f"sample_id not found: {sample_id}")


def normalize_dia_id(dia_id: str) -> str:
    return str(dia_id or "").replace(":", "_")


def make_event_id(sample_id: str, dia_id: str) -> str:
    return f"{sample_id}_{normalize_dia_id(dia_id)}"


def _iter_sessions(conversation: Dict[str, Any]) -> Iterable[Tuple[int, str, List[Dict[str, Any]]]]:
    sessions: List[Tuple[int, str, List[Dict[str, Any]]]] = []
    for key, value in conversation.items():
        if not str(key).startswith("session_") or str(key).endswith("_date_time"):
            continue
        try:
            idx = int(str(key).split("_", 1)[1])
        except Exception:
            continue
        if isinstance(value, list):
            dt = str(conversation.get(f"{key}_date_time", "") or "")
            sessions.append((idx, dt, list(value)))
    sessions.sort(key=lambda x: x[0])
    return sessions


def build_turns_for_session_write(sample: Dict[str, Any]) -> List[Dict[str, Any]]:
    conv = sample.get("conversation") or {}
    if not isinstance(conv, dict):
        raise ValueError("sample.conversation must be a dict")

    turns: List[Dict[str, Any]] = []
    for sess_idx, dt_str, sess_turns in _iter_sessions(conv):
        base_ts, _ = _parse_datetime(dt_str)
        for i, turn in enumerate(sess_turns):
            if not isinstance(turn, dict):
                continue
            dia_id = turn.get("dia_id")
            speaker = turn.get("speaker") or "Unknown"
            text = str(turn.get("text") or "").strip()
            if not text:
                continue
            if turn.get("blip_caption"):
                cap = str(turn.get("blip_caption") or "").strip()
                if cap and "[Image:" not in text:
                    text = f"{text} [Image: {cap}]"
            ts = base_ts + i * 60
            turns.append(
                {
                    "dia_id": str(dia_id) if dia_id else None,
                    "speaker": str(speaker),
                    "text": text,
                    "timestamp_iso": datetime.fromtimestamp(ts).isoformat(),
                    "session_idx": int(sess_idx),
                    "session_date_time": str(dt_str),
                    "blip_caption": (str(turn.get("blip_caption")).strip() if turn.get("blip_caption") else None),
                }
            )
    if not turns:
        raise ValueError("no turns built")
    return turns


def _flatten_evidence_refs(evidence_refs: List[Any]) -> List[str]:
    out: List[str] = []
    for ref in evidence_refs or []:
        for sub_ref in str(ref or "").replace(";", " ").split():
            sub_ref = sub_ref.strip()
            if re.match(r"^D(\d+):(\d+)$", sub_ref):
                out.append(sub_ref)
    return out


def sample_to_questions(sample: Dict[str, Any]) -> List[LocomoQuestion]:
    sample_id = str(sample.get("sample_id") or "conv-0")
    out: List[LocomoQuestion] = []
    for idx, qa in enumerate(sample.get("qa") or []):
        if not isinstance(qa, dict):
            continue
        category = int(qa.get("category") or 1)
        evidence_refs = _flatten_evidence_refs(list(qa.get("evidence") or []))
        out.append(
            LocomoQuestion(
                query_id=f"{sample_id}_q{idx}",
                text=str(qa.get("question") or ""),
                ground_truth=str(qa.get("answer") or ""),
                category=category,
                task=f"L{category}",
                evidence_refs=evidence_refs,
                evidence_ids=[make_event_id(sample_id, ref) for ref in evidence_refs],
            )
        )
    return out


def standardized_event_id_to_dia_id(sample_id: str, event_id: str) -> Optional[str]:
    value = str(event_id or "").strip()
    if not value:
        return None
    prefix = f"{sample_id}_"
    if value.startswith(prefix):
        tail = value[len(prefix):]
        if tail.startswith("D") and "_" in tail:
            return tail.replace("_", ":", 1)
    if value.startswith("D") and ":" in value:
        return value
    if value.startswith("D") and "_" in value:
        return value.replace("_", ":", 1)
    return None


def event_ids_to_dia_ids(sample_id: str, event_ids: List[Any]) -> List[str]:
    out: List[str] = []
    seen: set[str] = set()
    for item in event_ids or []:
        dia_id = standardized_event_id_to_dia_id(sample_id, str(item or ""))
        if dia_id and dia_id not in seen:
            seen.add(dia_id)
            out.append(dia_id)
    return out

