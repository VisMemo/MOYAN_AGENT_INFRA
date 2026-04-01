from __future__ import annotations

import sys
from pathlib import Path


def _benchmark_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if parent.name == "benchmark":
            return parent
    raise RuntimeError("benchmark root not found")


# benchmark/scripts is not a Python package; import the helper via path injection for tests.
sys.path.insert(0, str(_benchmark_root() / "scripts"))
from step2_extract_facts import _normalize_reference_time  # type: ignore  # noqa: E402


def test_normalize_reference_time_parses_locomo_format() -> None:
    assert _normalize_reference_time("1:05 pm on 5 July, 2023") == "2023-07-05 13:05"
    assert _normalize_reference_time("12:00 am on 1 January, 2024") == "2024-01-01 00:00"
    assert _normalize_reference_time("12:30 pm on 1 January, 2024") == "2024-01-01 12:30"


def test_normalize_reference_time_falls_back_on_unknown_format() -> None:
    assert _normalize_reference_time("not a datetime") == "not a datetime"
    assert _normalize_reference_time("") == ""
