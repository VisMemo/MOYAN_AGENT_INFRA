from __future__ import annotations

from typing import Any, Dict, List

from benchmark.shared.adapters.base import Query
from benchmark.shared.adapters.moyan_memory_qa_adapter import MoyanMemoryQAAdapter
from benchmark.shared.adapters.rerank_service import LLMRerankService, NoopRerankService
from benchmark.shared.adapters.rerank_types import EvidenceType, RetrievalCandidate, RerankConfig


class _FakeLLM:
    def __init__(self, text: str) -> None:
        self._text = text

    def generate(self, system_prompt: str, user_prompt: str) -> str:  # noqa: ARG002
        return self._text


def _cand(event_id: str, base_score: float) -> RetrievalCandidate:
    return RetrievalCandidate(
        query_text="q",
        evidence_text=f"ev={event_id}",
        evidence_type=EvidenceType.EVENT,
        event_id=event_id,
        base_score=base_score,
    )


def test_noop_rerank_keeps_base_order() -> None:
    cfg = RerankConfig(enabled=True, model="noop", weight_base=1.0, weight_rerank=0.0, weight_type=0.0)
    svc = NoopRerankService(cfg)
    results = svc.rerank("q", [_cand("e1", 0.1), _cand("e2", 0.9), _cand("e3", 0.4)])
    assert [r.candidate.event_id for r in results] == ["e2", "e3", "e1"]


def test_llm_rerank_uses_llm_scores_when_parseable() -> None:
    cfg = RerankConfig(enabled=True, model="llm", top_n=3, weight_base=0.0, weight_rerank=1.0, weight_type=0.0)
    llm = _FakeLLM('{"1": 0.1, "2": 0.95, "3": 0.2}')
    svc = LLMRerankService(llm, cfg)
    results = svc.rerank("q", [_cand("e1", 0.9), _cand("e2", 0.1), _cand("e3", 0.5)])
    assert [r.candidate.event_id for r in results] == ["e2", "e3", "e1"]


def test_llm_rerank_falls_back_to_base_when_output_invalid() -> None:
    cfg = RerankConfig(enabled=True, model="llm", top_n=3, weight_base=0.0, weight_rerank=1.0, weight_type=0.0)
    llm = _FakeLLM("nonsense")
    svc = LLMRerankService(llm, cfg)
    results = svc.rerank("q", [_cand("e1", 0.1), _cand("e2", 0.9), _cand("e3", 0.4)])
    assert [r.candidate.event_id for r in results] == ["e2", "e3", "e1"]


def test_adapter_does_not_mutate_shared_rerank_config() -> None:
    cfg = RerankConfig(enabled=True, model="noop", top_n=2)
    setattr(cfg, "rerank_pool_size", 5)

    adapter = MoyanMemoryQAAdapter(base_url="http://fake", tenant_id="locomo_bench", rerank_config=cfg)

    def _fake_search(_query: Query):  # type: ignore[no-untyped-def]
        evidence: List[Dict[str, Any]] = [
            {"event_id": "e1", "text": "t1", "score": 0.1, "source": "event_search"},
            {"event_id": "e2", "text": "t2", "score": 0.2, "source": "event_search"},
            {"event_id": "e3", "text": "t3", "score": 0.3, "source": "event_search"},
        ]
        return evidence, [{"api": "fake", "count": 3}]

    adapter._execute_fixed_3way_search = _fake_search  # type: ignore[method-assign]
    adapter._generate_answer = lambda _q, _e: "ok"  # type: ignore[method-assign]

    before = cfg.top_n
    adapter.answer(Query(query_id="q1", text="hello", task="L1", metadata={"sample_id": "conv-26"}))
    after = cfg.top_n
    assert before == after
