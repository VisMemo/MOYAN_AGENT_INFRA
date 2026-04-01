from __future__ import annotations

import argparse
import httpx
import pytest

from benchmark.suites.locomo.dataset import LocomoQuestion
from benchmark.suites.locomo.run_e2e import _build_aggregate_payload, _generate_official_answer, _render_report_md


class _FakeUsage:
    provider = "openrouter"
    model = "openai/gpt-4o-mini"
    prompt_tokens = 12
    completion_tokens = 3
    total_tokens = 15
    cost_usd = 0.001


class _FlakyAdapter:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.calls = 0

    def generate_with_usage(self, messages, response_format=None):  # noqa: ANN001, ARG002
        self.calls += 1
        item = self._responses.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def _question() -> LocomoQuestion:
    return LocomoQuestion(
        query_id="conv-26_q0",
        text="When did Caroline give a speech at a school?",
        ground_truth="7 May 2023",
        category=2,
        task="L2",
        evidence_refs=["D1:1"],
        evidence_ids=["conv-26_D1_1"],
    )


def _evidence() -> list[dict[str, object]]:
    return [
        {
            "event_id": "conv-26_D1_1",
            "source": "dialogue",
            "timestamp_iso": "2023-05-08T10:00:00",
            "text": "I gave a speech at a school yesterday.",
        }
    ]


@pytest.mark.asyncio
async def test_generate_official_answer_retries_then_succeeds() -> None:
    adapter = _FlakyAdapter(
        [
            httpx.ReadTimeout("rate limited"),
            ("7 May 2023", _FakeUsage()),
        ]
    )

    result = await _generate_official_answer(
        llm_adapter=adapter,
        question=_question(),
        evidence_details=_evidence(),
        evidence_limit=20,
        prompt_style="omnimemory",
        llm_policy="require",
        save_prompt=False,
        qa_retries=3,
        qa_retry_backoff_seconds=0.0,
        qa_required=False,
    )

    assert result.answer == "7 May 2023"
    assert result.error is None
    assert result.attempts == 2
    assert result.usage is not None
    assert adapter.calls == 2


@pytest.mark.asyncio
async def test_generate_official_answer_fails_open_when_not_required() -> None:
    adapter = _FlakyAdapter([httpx.ReadTimeout("still rate limited")] * 3)

    result = await _generate_official_answer(
        llm_adapter=adapter,
        question=_question(),
        evidence_details=_evidence(),
        evidence_limit=20,
        prompt_style="omnimemory",
        llm_policy="require",
        save_prompt=True,
        qa_retries=3,
        qa_retry_backoff_seconds=0.0,
        qa_required=False,
    )

    assert result.answer == ""
    assert result.error is not None
    assert "ReadTimeout" in result.error
    assert result.attempts == 3
    assert result.prompt is not None
    assert adapter.calls == 3


@pytest.mark.asyncio
async def test_generate_official_answer_raises_when_required() -> None:
    adapter = _FlakyAdapter([httpx.ReadTimeout("still rate limited")] * 2)

    with pytest.raises(httpx.ReadTimeout):
        await _generate_official_answer(
            llm_adapter=adapter,
            question=_question(),
            evidence_details=_evidence(),
            evidence_limit=20,
            prompt_style="omnimemory",
            llm_policy="require",
            save_prompt=False,
            qa_retries=2,
            qa_retry_backoff_seconds=0.0,
            qa_required=True,
        )

    assert adapter.calls == 2


def test_partial_aggregate_and_report_capture_missing_queries() -> None:
    question = _question()
    missing = LocomoQuestion(
        query_id="conv-26_q1",
        text="Where did Caroline move from?",
        ground_truth="Sweden",
        category=4,
        task="L4",
        evidence_refs=["D2:1"],
        evidence_ids=["conv-26_D2_1"],
    )
    args = argparse.Namespace(
        run_tag="qa_resilience",
        use_server_answer=False,
        qa_prompt_style="omnimemory",
        tenant="locomo_bench_test",
        commit_id="commit_test",
        strategy="dialog_v2_test",
        topk=20,
        disable_event_route=False,
        disable_evidence_route=False,
        disable_knowledge_route=False,
        disable_entity_route=False,
        disable_time_route=False,
        dialog_v2_test_disabled_routes="event,knowledge,entity",
    )
    rows = [
        {
            "query_id": question.query_id,
            "task": question.task,
            "official_category": question.category,
            "official_f1": 0.0,
            "official_recall": 1.0,
            "gold_hit": True,
            "qa_error": "ReadTimeout: rate limited",
        }
    ]

    aggregate = _build_aggregate_payload(
        args=args,
        session_id="conv-26",
        qa_model_info="openrouter/openai/gpt-4o-mini",
        judge_model_info="openrouter/openai/gpt-4o-mini",
        questions=[question, missing],
        rows=rows,
        official={"overall_f1": 0.0, "overall_recall": 1.0, "by_category": {}},
        by_task={},
        judge_enabled=False,
        judge_error=None,
        j_overall_binary=None,
        per_category_accuracy={},
        judged=0,
        correct=0,
        write_latency_ms=0.0,
        retrieval_wall_ms=[],
        qa_stage_ms=[],
        total_stage_ms=[],
        per_api_ms={},
        retrieval_prompt_tokens=[],
        retrieval_completion_tokens=[],
        retrieval_total_cost=[],
        qa_prompt_tokens=[],
        qa_completion_tokens=[],
        dialog_v2_test_ablation={
            "disabled_routes": ["entity", "event", "knowledge"],
            "disabled_backlinks": ["event"],
            "disabled_signals": ["event", "graph_signal"],
            "source_native_only": True,
        },
        run_errors=["RuntimeError: sample aborted late"],
    )

    assert aggregate["partial"] is True
    assert aggregate["completed_queries"] == 1
    assert aggregate["missing_query_ids"] == ["conv-26_q1"]
    assert aggregate["qa_failures"] == 1
    assert aggregate["query_failures"] == 1
    assert aggregate["gold_hit_count"] == 1
    assert aggregate["gold_hit_queries"] == 1
    assert aggregate["gold_hit_rate"] == 1.0
    assert aggregate["failure_examples"]
    assert aggregate["meta"]["route_toggles"] == {
        "event": False,
        "evidence": True,
        "knowledge": False,
        "entity": False,
        "time": True,
    }
    assert aggregate["meta"]["dialog_v2_test_ablation"] == {
        "disabled_routes": ["entity", "event", "knowledge"],
        "disabled_backlinks": ["event"],
        "disabled_signals": ["event", "graph_signal"],
        "source_native_only": True,
    }

    report = _render_report_md(aggregate)
    assert "Missing Queries" in report
    assert "Failure Examples" in report
    assert "gold_hit_at_topk" in report
    assert "Retrieval Setup" in report
    assert "dialog_v2_test_ablation" in report
    assert "conv-26_q1" in report
