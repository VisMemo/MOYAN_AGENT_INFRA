from pathlib import Path

from benchmark.suites.locomo.ablation.matrix import spec_by_name
from benchmark.suites.locomo.ablation.run_suite import (
    _mask_command,
    build_run_command,
    parse_sample_ids,
    parse_spec_names,
    resolve_specs,
)


def test_build_run_command_uses_dialog_v2_test_and_output_dir(tmp_path: Path) -> None:
    spec = spec_by_name("no_time_route")
    cmd = build_run_command(
        repo_root=Path("/repo"),
        spec=spec,
        output_dir=tmp_path / spec.name,
        sample_id="0",
        limit=None,
        base_url="http://127.0.0.1:18080",
        tenant_id="tenant_x",
        user_prefix="locomo_user",
        topk=20,
        concurrency=5,
        query_retries=3,
        qa_retries=5,
        qa_prompt_style="ever_memos",
        reranker_pool_size=80,
        openrouter_api_key="sk-test",
    )
    assert "--strategy" in cmd
    assert "dialog_v2_test" in cmd
    assert "--dialog-v2-test-disabled-routes" in cmd
    assert "time" in cmd
    assert "--dialog-v2-test-disabled-signals" in cmd
    assert "--output-dir" in cmd
    assert str(tmp_path / spec.name) in cmd


def test_mask_command_hides_api_key_value() -> None:
    masked = _mask_command(["python", "tool.py", "--byok-api-key", "sk-secret", "--other", "value"])
    assert masked == ["python", "tool.py", "--byok-api-key", "***", "--other", "value"]


def test_parse_sample_ids_keeps_order() -> None:
    assert parse_sample_ids("conv-26, conv-30,conv-50") == ["conv-26", "conv-30", "conv-50"]


def test_parse_spec_names_keeps_order() -> None:
    assert parse_spec_names("baseline_rerank_only, no_time_route") == ["baseline_rerank_only", "no_time_route"]


def test_resolve_specs_filters_default_list_without_reordering() -> None:
    specs = resolve_specs("plain_semantic_rag,baseline_rerank_only")
    assert [spec.name for spec in specs] == ["baseline_rerank_only", "plain_semantic_rag"]
