from benchmark.suites.locomo.ablation.matrix import default_ablation_specs, spec_by_name


def test_default_ablation_specs_order_is_stable() -> None:
    specs = default_ablation_specs()
    assert [spec.name for spec in specs] == [
        "baseline_rerank_only",
        "no_event_route",
        "no_evidence_route",
        "no_time_route",
        "plain_semantic_rag",
    ]


def test_plain_semantic_rag_flags_match_design() -> None:
    spec = spec_by_name("plain_semantic_rag")
    flags = spec.cli_flags(reranker_pool_size=80)
    assert "--dialog-v2-test-disabled-routes" in flags
    assert "event,knowledge,entity,time" in flags
    assert "--dialog-v2-test-disabled-backlinks" in flags
    assert "event" in flags
    assert "--dialog-v2-test-disabled-signals" in flags
    assert "--dialog-v2-test-source-native-only" in flags
    assert "--dialog-v2-reranker-enabled" not in flags


def test_baseline_enables_reranker_flags() -> None:
    spec = spec_by_name("baseline_rerank_only")
    flags = spec.cli_flags(reranker_pool_size=64)
    assert "--dialog-v2-reranker-enabled" in flags
    assert "64" in flags
