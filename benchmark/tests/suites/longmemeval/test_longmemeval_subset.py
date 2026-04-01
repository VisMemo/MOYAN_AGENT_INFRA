from __future__ import annotations

from benchmark.data.LongMemEval.longmemeval_subset import (
    LONGMEMEVAL_QUESTION_TYPES,
    build_subset_payload,
    distribution,
    render_subset_report_md,
    stratified_sample,
)


def _make_items(counts: dict[str, int]) -> list[dict]:
    items: list[dict] = []
    for qt, n in counts.items():
        for i in range(n):
            items.append({"question_id": f"{qt}_{i}", "question_type": qt})
    return items


def test_distribution_counts() -> None:
    items = _make_items({"a": 2, "b": 1})
    assert distribution(items) == {"a": 2, "b": 1}


def test_stratified_sample_is_deterministic() -> None:
    full = _make_items(
        {
            "single-session-preference": 3,
            "single-session-assistant": 5,
            "temporal-reasoning": 7,
            "multi-session": 9,
            "knowledge-update": 11,
            "single-session-user": 13,
        }
    )
    a, plan_a = stratified_sample(full, n=12, seed=42, allowed_values=LONGMEMEVAL_QUESTION_TYPES)
    b, plan_b = stratified_sample(full, n=12, seed=42, allowed_values=LONGMEMEVAL_QUESTION_TYPES)
    assert [x["question_id"] for x in a] == [x["question_id"] for x in b]
    assert plan_a == plan_b


def test_stratified_sample_preserves_bucket_presence() -> None:
    full = _make_items({t: 10 for t in LONGMEMEVAL_QUESTION_TYPES})
    subset, _ = stratified_sample(full, n=60, seed=1, allowed_values=LONGMEMEVAL_QUESTION_TYPES)
    sub_dist = distribution(subset)
    assert set(sub_dist.keys()) == set(LONGMEMEVAL_QUESTION_TYPES)


def test_render_subset_report_md_smoke(tmp_path) -> None:
    src = tmp_path / "src.json"
    src.write_text("[]", encoding="utf-8")
    full = _make_items({t: 2 for t in LONGMEMEVAL_QUESTION_TYPES})
    subset, _ = stratified_sample(full, n=6, seed=7, allowed_values=LONGMEMEVAL_QUESTION_TYPES)
    payload = build_subset_payload(
        dataset="LongMemEval/oracle",
        source_path=src,
        items_full=full,
        items_subset=subset,
        seed=7,
        sampling="test",
    )
    md = render_subset_report_md(payload)
    assert "LongMemEval Subset Report" in md
    assert "Distribution" in md
