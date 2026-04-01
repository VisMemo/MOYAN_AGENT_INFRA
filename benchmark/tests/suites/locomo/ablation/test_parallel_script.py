from pathlib import Path


def _benchmark_root() -> Path:
    for parent in Path(__file__).resolve().parents:
        if parent.name == "benchmark":
            return parent
    raise RuntimeError("benchmark root not found")


def test_parallel_script_preserves_wait_all_exit_code() -> None:
    script_path = _benchmark_root() / "suites" / "locomo" / "ablation" / "scripts" / "run_locomo_ablation_parallel_5keys.sh"
    text = script_path.read_text(encoding="utf-8")

    assert "if wait_all; then" in text
    assert "if ! wait_all; then" not in text
