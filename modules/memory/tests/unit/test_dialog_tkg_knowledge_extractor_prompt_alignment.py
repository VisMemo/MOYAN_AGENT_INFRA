from __future__ import annotations

import re
from pathlib import Path

from modules.memory.application.knowledge_extractor_dialog_tkg_v1 import SYSTEM_PROMPT


def _norm(s: str) -> str:
    return re.sub(r"\s+", " ", (s or "").strip())


def test_dialog_tkg_knowledge_extractor_prompt_matches_benchmark_v2() -> None:
    bench_path = (
        Path(__file__).resolve().parents[4]
        / "benchmark"
        / "v2"
        / "prompts"
        / "tkg_knowledge_extractor_system_prompt_v1.txt"
    )
    bench = bench_path.read_text(encoding="utf-8")
    assert _norm(SYSTEM_PROMPT) == _norm(bench)

