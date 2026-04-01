from __future__ import annotations

from typing import Any, Dict, List

from benchmark.shared.adapters.base import Query
from benchmark.shared.adapters.local_adapter import LocalAdapter
from benchmark.shared.adapters.moyan_memory_qa_adapter import DummyLLMClient, MoyanMemoryQAAdapter


class PlannerStub(DummyLLMClient):
    """Planner stub that always emits a fixed two-call plan."""

    def __init__(self) -> None:
        super().__init__(mode="planner")

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        # Emit a plan with two search_basic calls to exercise multi-call logic.
        return """
        {
          "calls": [
            {"op": "search_basic", "args": {"query": "Alice Paris conference", "topk": 5}},
            {"op": "search_basic", "args": {"query": "remote work Berlin", "topk": 5}}
          ]
        }
        """


class QAStub(DummyLLMClient):
    """QA stub that echoes how many evidence items it saw."""

    def __init__(self) -> None:
        super().__init__(mode="qa")

    def generate(self, system_prompt: str, user_prompt: str) -> str:
        # Count "- [" occurrences as a proxy for evidence items.
        count = user_prompt.count("- [")
        return f"Dummy QA answer with {count} evidence items."


def _make_events() -> List[Dict[str, Any]]:
    return [
        {
            "event_id": "e1",
            "timestamp": 1,
            "text": "Alice went to Paris for a conference.",
            "participants": ["alice"],
        },
        {
            "event_id": "e2",
            "timestamp": 2,
            "text": "After returning home to Berlin, Alice worked remotely for the whole day.",
            "participants": ["alice"],
        },
        {
            "event_id": "e3",
            "timestamp": 3,
            "text": "Completely unrelated small talk.",
            "participants": ["bob"],
        },
    ]


def test_moyan_memory_qa_adapter_with_local_inner_multi_call() -> None:
    """End-to-end smoke test using LocalAdapter + stub LLMs.

    Verifies that:
    - events are ingested into the inner adapter,
    - planner-produced multi-call plan triggers multiple searches,
    - evidence is collected and passed to QA stub,
    - the final answer and evidence IDs are wired into the result dict.
    """
    inner = LocalAdapter()
    adapter = MoyanMemoryQAAdapter(
        inner_adapter=inner,
        planner_client=PlannerStub(),
        qa_client=QAStub(),
        max_rounds=2,
    )

    events = _make_events()
    adapter.ingest_events(events)

    query = Query(
        query_id="q1",
        text="What did Alice do after returning from Paris?",
        task="L2",
        metadata=None,
        filters=None,
        top_k=5,
    )

    # retrieve_raw should still delegate to inner adapter on the original query.
    retrieval = adapter.retrieve_raw(query)
    assert retrieval["query_id"] == "q1"

    # answer() should execute the planner plan and collect evidence.
    result = adapter.answer(query)

    assert result["query_id"] == "q1"
    assert result["adapter"] == adapter.name
    assert isinstance(result.get("answer"), str)
    # In QAStub we encode the evidence count into the answer text.
    assert "evidence items" in result["answer"]

    evidence_ids = result.get("evidence") or []
    # We expect at least one event id from the ingested events to appear.
    assert any(eid in {"e1", "e2", "e3"} for eid in evidence_ids)

    debug = result.get("debug") or {}
    executed_calls = debug.get("executed_calls") or []
    # Multi-call plan: we should see up to max_rounds calls executed.
    assert len(executed_calls) == 2
    assert all(call["op"].startswith("search_") for call in executed_calls)
