#!/usr/bin/env python3
from __future__ import annotations

import argparse
import hashlib
import json
import random
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence


QUESTION_TYPES = {
    "single-session-user",
    "single-session-assistant",
    "single-session-preference",
    "multi-session",
    "knowledge-update",
    "temporal-reasoning",
}

REQUIRED_KEYS = (
    "question_id",
    "question_type",
    "question",
    "question_date",
    "answer",
    "answer_session_ids",
    "haystack_dates",
    "haystack_session_ids",
    "haystack_sessions",
)


@dataclass(frozen=True)
class LongMemEvalItem:
    question_id: str
    question_type: str
    question: str
    question_date: str
    answer: str
    answer_session_ids: List[str]
    haystack_dates: List[str]
    haystack_session_ids: List[str]
    haystack_sessions: List[List[Dict[str, Any]]]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "question_id": self.question_id,
            "question_type": self.question_type,
            "question": self.question,
            "question_date": self.question_date,
            "answer": self.answer,
            "answer_session_ids": list(self.answer_session_ids),
            "haystack_dates": list(self.haystack_dates),
            "haystack_session_ids": list(self.haystack_session_ids),
            "haystack_sessions": list(self.haystack_sessions),
        }


def _default_input_path() -> Path:
    here = Path(__file__).resolve().parent
    return here / "data" / "longmemeval_s_cleaned.json"


def _default_output_path() -> Path:
    here = Path(__file__).resolve().parent
    return here / "data" / "longmemeval_s_cleaned.prepared.json"


def _default_meta_path() -> Path:
    here = Path(__file__).resolve().parent
    return here / "data" / "longmemeval_s_cleaned.meta.json"


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()


def _validate_turn(
    turn: Any,
    *,
    item_idx: int,
    session_idx: int,
    turn_idx: int,
) -> Optional[Dict[str, Any]]:
    if not isinstance(turn, dict):
        raise ValueError(
            f"item[{item_idx}] session[{session_idx}] turn[{turn_idx}] must be a dict"
        )
    role = str(turn.get("role") or "").strip()
    content = str(turn.get("content") or "").strip()
    if not role:
        raise ValueError(
            f"item[{item_idx}] session[{session_idx}] turn[{turn_idx}] missing role"
        )
    if not content:
        return None
    return {"role": role, "content": content, **{k: v for k, v in turn.items() if k not in {"role", "content"}}}


def _validate_item(raw: Any, *, item_idx: int) -> LongMemEvalItem:
    if not isinstance(raw, dict):
        raise ValueError(f"item[{item_idx}] must be a dict")

    missing = [key for key in REQUIRED_KEYS if key not in raw]
    if missing:
        raise ValueError(f"item[{item_idx}] missing keys: {missing}")

    question_id = str(raw.get("question_id") or "").strip()
    question_type = str(raw.get("question_type") or "").strip()
    question = str(raw.get("question") or "").strip()
    question_date = str(raw.get("question_date") or "").strip()
    answer = str(raw.get("answer") or "").strip()
    answer_session_ids = [str(x).strip() for x in (raw.get("answer_session_ids") or []) if str(x).strip()]
    haystack_dates = [str(x).strip() for x in (raw.get("haystack_dates") or []) if str(x).strip()]
    haystack_session_ids = [str(x).strip() for x in (raw.get("haystack_session_ids") or []) if str(x).strip()]
    haystack_sessions_raw = list(raw.get("haystack_sessions") or [])

    if not question_id:
        raise ValueError(f"item[{item_idx}] missing question_id")
    if question_type not in QUESTION_TYPES:
        raise ValueError(f"item[{item_idx}] invalid question_type: {question_type}")
    if not question:
        raise ValueError(f"item[{item_idx}] missing question")
    if not question_date:
        raise ValueError(f"item[{item_idx}] missing question_date")
    if not answer:
        raise ValueError(f"item[{item_idx}] missing answer")
    if not answer_session_ids:
        raise ValueError(f"item[{item_idx}] missing answer_session_ids")
    if not (
        len(haystack_dates) == len(haystack_session_ids) == len(haystack_sessions_raw)
    ):
        raise ValueError(
            f"item[{item_idx}] haystack lists not aligned: "
            f"dates={len(haystack_dates)} ids={len(haystack_session_ids)} sessions={len(haystack_sessions_raw)}"
        )

    haystack_sessions: List[List[Dict[str, Any]]] = []
    for session_idx, session in enumerate(haystack_sessions_raw):
        if not isinstance(session, list):
            raise ValueError(f"item[{item_idx}] session[{session_idx}] must be a list")
        turns = []
        for turn_idx, turn in enumerate(session):
            validated = _validate_turn(
                turn,
                item_idx=item_idx,
                session_idx=session_idx,
                turn_idx=turn_idx,
            )
            if validated is not None:
                turns.append(validated)
        if not turns:
            raise ValueError(f"item[{item_idx}] session[{session_idx}] is empty")
        haystack_sessions.append(turns)

    unknown_answer_sessions = [
        sid for sid in answer_session_ids if sid not in set(haystack_session_ids)
    ]
    if unknown_answer_sessions:
        raise ValueError(
            f"item[{item_idx}] answer_session_ids not in haystack_session_ids: {unknown_answer_sessions}"
        )

    return LongMemEvalItem(
        question_id=question_id,
        question_type=question_type,
        question=question,
        question_date=question_date,
        answer=answer,
        answer_session_ids=answer_session_ids,
        haystack_dates=haystack_dates,
        haystack_session_ids=haystack_session_ids,
        haystack_sessions=haystack_sessions,
    )


def load_items(path: Path) -> List[LongMemEvalItem]:
    raw = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(raw, list):
        raise ValueError("LongMemEval input must be a list")
    return [_validate_item(item, item_idx=idx) for idx, item in enumerate(raw)]


def select_items(
    items: Sequence[LongMemEvalItem],
    *,
    offset: int,
    limit: int,
    question_types: Sequence[str],
    question_ids: Sequence[str],
    shuffle: bool,
    seed: int,
) -> List[LongMemEvalItem]:
    selected = list(items)
    question_type_set = {str(x).strip() for x in question_types if str(x).strip()}
    question_id_set = {str(x).strip() for x in question_ids if str(x).strip()}

    if question_type_set:
        selected = [item for item in selected if item.question_type in question_type_set]
    if question_id_set:
        selected = [item for item in selected if item.question_id in question_id_set]
    if shuffle:
        rng = random.Random(seed)
        rng.shuffle(selected)
    if offset > 0:
        selected = selected[offset:]
    if limit > 0:
        selected = selected[:limit]
    return selected


def build_meta(
    *,
    source_path: Path,
    source_sha256: str,
    selected_items: Sequence[LongMemEvalItem],
    input_items: Sequence[LongMemEvalItem],
    args: argparse.Namespace,
) -> Dict[str, Any]:
    question_type_counter = Counter(item.question_type for item in selected_items)
    haystack_sizes = [len(item.haystack_sessions) for item in selected_items]
    answer_sizes = [len(item.answer_session_ids) for item in selected_items]
    abstention_count = sum(1 for item in selected_items if item.question_id.endswith("_abs"))
    return {
        "dataset": "LongMemEval-S cleaned",
        "source_path": str(source_path),
        "source_sha256": source_sha256,
        "input_items": len(input_items),
        "selected_items": len(selected_items),
        "selection": {
            "offset": int(args.offset),
            "limit": int(args.limit),
            "question_types": list(args.question_type or []),
            "question_ids": list(args.question_id or []),
            "shuffle": bool(args.shuffle),
            "seed": int(args.seed),
        },
        "distribution": dict(sorted(question_type_counter.items())),
        "abstention_count": abstention_count,
        "haystack_sessions": {
            "min": min(haystack_sizes) if haystack_sizes else 0,
            "max": max(haystack_sizes) if haystack_sizes else 0,
            "mean": (sum(haystack_sizes) / len(haystack_sizes)) if haystack_sizes else 0.0,
        },
        "answer_sessions": {
            "min": min(answer_sizes) if answer_sizes else 0,
            "max": max(answer_sizes) if answer_sizes else 0,
            "mean": (sum(answer_sizes) / len(answer_sizes)) if answer_sizes else 0.0,
        },
    }


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Validate and select LongMemEval-S cleaned data for local benchmarking."
    )
    parser.add_argument("--input", type=str, default=str(_default_input_path()))
    parser.add_argument("--output", type=str, default=str(_default_output_path()))
    parser.add_argument("--meta-output", type=str, default=str(_default_meta_path()))
    parser.add_argument("--limit", type=int, default=0)
    parser.add_argument("--offset", type=int, default=0)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--shuffle", action="store_true")
    parser.add_argument("--question-type", action="append", default=[])
    parser.add_argument("--question-id", action="append", default=[])
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    input_path = Path(str(args.input)).expanduser().resolve()
    if not input_path.exists():
        raise SystemExit(f"Input file not found: {input_path}")

    items = load_items(input_path)
    selected = select_items(
        items,
        offset=max(0, int(args.offset)),
        limit=max(0, int(args.limit)),
        question_types=list(args.question_type or []),
        question_ids=list(args.question_id or []),
        shuffle=bool(args.shuffle),
        seed=int(args.seed),
    )

    meta = build_meta(
        source_path=input_path,
        source_sha256=_sha256_file(input_path),
        selected_items=selected,
        input_items=items,
        args=args,
    )

    meta_output = Path(str(args.meta_output)).expanduser().resolve()
    meta_output.parent.mkdir(parents=True, exist_ok=True)
    meta_output.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

    if str(args.output).strip():
        output_path = Path(str(args.output)).expanduser().resolve()
        output_path.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "meta": meta,
            "items": [item.to_dict() for item in selected],
        }
        output_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"wrote selected dataset -> {output_path}")

    print(f"validated items: {len(items)}")
    print(f"selected items: {len(selected)}")
    print(f"meta -> {meta_output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
