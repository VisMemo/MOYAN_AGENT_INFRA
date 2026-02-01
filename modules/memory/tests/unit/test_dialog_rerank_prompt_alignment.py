from __future__ import annotations

import re
from pathlib import Path

from modules.memory.application.rerank_dialog_v1 import RERANK_PROMPT


def _repo_root() -> Path:
    return Path(__file__).resolve().parents[4]


def _extract_benchmark_prompt() -> str:
    text = (_repo_root() / "benchmark" / "adapters" / "rerank_service.py").read_text(encoding="utf-8")
    m = re.search(r'RERANK_PROMPT\s*=\s*\"\"\"(.*?)\"\"\"', text, re.S)
    assert m, "RERANK_PROMPT not found in benchmark/adapters/rerank_service.py"
    return m.group(1)


def _norm(s: str) -> str:
    return "\n".join([ln.rstrip() for ln in (s or "").replace("\r\n", "\n").split("\n")]).strip()


def test_dialog_rerank_prompt_matches_benchmark() -> None:
    bench = _extract_benchmark_prompt()
    assert _norm(RERANK_PROMPT) == _norm(bench)
