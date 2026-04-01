from __future__ import annotations

import asyncio

from modules.memory.contracts.memory_models import Hit, MemoryEntry, SearchFilters, SearchResult
from modules.memory.retrieval import retrieval


class _StubStoreV2:
    def __init__(self) -> None:
        self.calls: list[dict] = []

    async def search(self, query: str, *, topk: int = 10, filters: SearchFilters | None = None, expand_graph: bool = True, threshold=None, scope=None) -> SearchResult:  # type: ignore[override]
        self.calls.append({"api": "search", "topk": topk, "filters": filters.model_dump(exclude_none=True) if filters else None})
        src = list((filters.source or []) if filters else [])
        if set(src) == {"tkg_dialog_event_index_v1"} or set(src) == {"tkg_dialog_event_index_v1", "dialog_session_write_v1"}:
            hits = [
                Hit(
                    id="e1",
                    score=0.95,
                    entry=MemoryEntry(
                        kind="semantic",
                        modality="text",
                        contents=["Graph Event 1 Fee details here"],
                        metadata={"tkg_event_id": "e1", "event_id": "conv-1_D1_1", "timestamp_iso": "2025-01-01T00:00:00+00:00"},
                    ),
                ),
                Hit(
                    id="e2",
                    score=0.85,
                    entry=MemoryEntry(
                        kind="semantic",
                        modality="text",
                        contents=["Graph Event 2"],
                        metadata={"tkg_event_id": "e2", "event_id": "conv-1_D1_2", "timestamp_iso": "2025-01-02T00:00:00+00:00"},
                    ),
                ),
            ]
            return SearchResult(hits=hits)
        if src == ["tkg_dialog_utterance_index_v1"]:
            hits = [
                Hit(
                    id="u1",
                    score=0.8,
                    entry=MemoryEntry(
                        kind="semantic",
                        modality="text",
                        contents=["Utterance A"],
                        metadata={"tkg_event_id": "e1"},
                    ),
                ),
                Hit(
                    id="u2",
                    score=0.7,
                    entry=MemoryEntry(
                        kind="semantic",
                        modality="text",
                        contents=["Utterance B"],
                        metadata={"tkg_event_id": "e3"},
                    ),
                ),
                Hit(
                    id="u3",
                    score=0.6,
                    entry=MemoryEntry(
                        kind="semantic",
                        modality="text",
                        contents=["Utterance C"],
                        metadata={"tkg_event_id": "e3"},
                    ),
                ),
                Hit(
                    id="u4",
                    score=0.5,
                    entry=MemoryEntry(
                        kind="semantic",
                        modality="text",
                        contents=["Utterance D"],
                        metadata={"tkg_event_id": "e4"},
                    ),
                ),
                Hit(
                    id="u5",
                    score=0.4,
                    entry=MemoryEntry(
                        kind="semantic",
                        modality="text",
                        contents=["Utterance E"],
                        metadata={"tkg_event_id": "e5"},
                    ),
                ),
            ]
            return SearchResult(hits=hits)
        return SearchResult(hits=[])

    async def graph_explain_event_evidence(self, *, tenant_id: str, event_id: str) -> dict:  # type: ignore[override]
        self.calls.append({"api": "graph_explain_event_evidence", "event_id": event_id})
        return {"utterances": [{"id": "u"}], "entities": [{"id": "ent"}], "knowledge": []}

    async def graph_list_events(self, *, tenant_id: str, entity_id: str | None = None, limit: int = 100, **kwargs) -> list[dict]:  # type: ignore[override]
        self.calls.append({"api": "graph_list_events", "entity_id": entity_id, "limit": limit})
        return []

    async def graph_resolve_entities(self, *, tenant_id: str, name: str, entity_type: str | None = None, limit: int = 20) -> list[dict]:  # type: ignore[override]
        self.calls.append({"api": "graph_resolve_entities", "name": name, "limit": limit})
        return []

    async def graph_list_timeslices_range(self, *, tenant_id: str, start_iso: str | None, end_iso: str | None, kind: str | None = None, limit: int = 200) -> list[dict]:  # type: ignore[override]
        self.calls.append({"api": "graph_list_timeslices_range", "start": start_iso, "end": end_iso})
        return []


def test_retrieval_dialog_v2_dynamic_fill_keeps_graph_hits_and_fills_with_vec() -> None:
    async def _run() -> None:
        store = _StubStoreV2()
        res = await retrieval(
            store,  # type: ignore[arg-type]
            tenant_id="t",
            user_tokens=["u:alice"],
            query="Ask about Caroline",
            strategy="dialog_v2",
            candidate_k=5,
            topk=5,
            debug=True,
            enable_entity_route=False,
            enable_time_route=False,
        )

        evidence = res["evidence"]
        assert len(evidence) == 5
        # event vector hits must be retained (logical ids preferred when present)
        assert "conv-1_D1_1" in evidence and "conv-1_D1_2" in evidence
        # e3 should only appear once (dedup)
        assert evidence.count("e3") == 1
        # e1 should include desc in evidence text
        e1 = next(item for item in res["evidence_details"] if item.get("event_id") == "conv-1_D1_1")
        assert "Graph Event 1" in (e1.get("text") or "")
        assert "Fee details here" in (e1.get("text") or "")

        dbg = res.get("debug", {})
        apis = [c.get("api") for c in dbg.get("executed_calls", [])]
        assert "event_search_event_vec" in apis
        assert "event_search_utterance_vec" in apis

    asyncio.run(_run())


def test_retrieval_dialog_v2_vec_supports_multi_event_ids() -> None:
    async def _run() -> None:
        class _StubStore:
            async def graph_search_v1(self, *, tenant_id: str, query: str, topk: int = 10, source_id=None, include_evidence: bool = True) -> dict:  # type: ignore[override]
                return {"items": []}

            async def search(self, query: str, *, topk: int = 10, filters: SearchFilters | None = None, expand_graph: bool = True, threshold=None, scope=None) -> SearchResult:  # type: ignore[override]
                src = list((filters.source or []) if filters else [])
                if src == ["tkg_dialog_utterance_index_v1"]:
                    hits = [
                        Hit(
                            id="u1",
                            score=0.9,
                            entry=MemoryEntry(
                                kind="semantic",
                                modality="text",
                                contents=["Utterance A"],
                                metadata={"tkg_event_ids": ["e10", "e11"]},
                            ),
                        )
                    ]
                    return SearchResult(hits=hits)
                return SearchResult(hits=[])

            async def graph_explain_event_evidence(self, *, tenant_id: str, event_id: str) -> dict:  # type: ignore[override]
                return {}

            async def graph_list_events(self, *, tenant_id: str, entity_id: str | None = None, limit: int = 100, **kwargs) -> list[dict]:  # type: ignore[override]
                return []

            async def graph_resolve_entities(self, *, tenant_id: str, name: str, entity_type: str | None = None, limit: int = 20) -> list[dict]:  # type: ignore[override]
                return []

            async def graph_list_timeslices_range(self, *, tenant_id: str, start_iso: str | None, end_iso: str | None, kind: str | None = None, limit: int = 200) -> list[dict]:  # type: ignore[override]
                return []

        store = _StubStore()
        res = await retrieval(
            store,  # type: ignore[arg-type]
            tenant_id="t",
            user_tokens=["u:alice"],
            query="What happened",
            strategy="dialog_v2",
            candidate_k=2,
            topk=2,
            debug=True,
            enable_entity_route=False,
            enable_time_route=False,
        )
        evidence = res["evidence"]
        assert "e10" in evidence
        assert "e11" in evidence

    asyncio.run(_run())


def test_retrieval_dialog_v2_entity_and_time_routes_add_candidates() -> None:
    async def _run() -> None:
        class _EntityTimeStore(_StubStoreV2):
            async def search(self, query: str, *, topk: int = 10, filters: SearchFilters | None = None, expand_graph: bool = True, threshold=None, scope=None) -> SearchResult:  # type: ignore[override]
                # Focus this test on entity/time routes by suppressing vector hits.
                return SearchResult(hits=[])

            async def graph_resolve_entities(self, *, tenant_id: str, name: str, entity_type: str | None = None, limit: int = 20) -> list[dict]:  # type: ignore[override]
                return [{"entity_id": "ent1", "score": 0.9}]

            async def graph_list_events(self, *, tenant_id: str, entity_id: str | None = None, limit: int = 100, **kwargs) -> list[dict]:  # type: ignore[override]
                if entity_id == "ent1":
                    return [{"id": "e10"}]
                return []

            async def graph_list_timeslices_range(self, *, tenant_id: str, start_iso: str | None, end_iso: str | None, kind: str | None = None, limit: int = 200) -> list[dict]:  # type: ignore[override]
                return [{"id": "ts1", "event_ids": ["e11"]}]

        store = _EntityTimeStore()
        res = await retrieval(
            store,  # type: ignore[arg-type]
            tenant_id="t",
            user_tokens=["u:alice"],
            query="Caroline on 2024-01-01",
            strategy="dialog_v2",
            candidate_k=5,
            topk=5,
            debug=True,
            entity_hints=["Caroline"],
            time_hints={"start_iso": "2024-01-01T00:00:00+00:00", "end_iso": "2024-01-01T23:59:59+00:00"},
        )

        evidence = res["evidence"]
        assert "e10" in evidence
        assert "e11" in evidence

    asyncio.run(_run())


def test_retrieval_dialog_v2_fact_route_adds_candidates() -> None:
    async def _run() -> None:
        class _FactStore(_StubStoreV2):
            async def graph_search_v1(self, *, tenant_id: str, query: str, topk: int = 10, source_id=None, include_evidence: bool = True) -> dict:  # type: ignore[override]
                return {"items": []}

            async def search(self, query: str, *, topk: int = 10, filters: SearchFilters | None = None, expand_graph: bool = True, threshold=None, scope=None) -> SearchResult:  # type: ignore[override]
                src = list((filters.source or []) if filters else [])
                if src == ["locomo_text_pipeline"]:
                    hit = Hit(
                        id="fact-1",
                        score=1.0,
                        entry=MemoryEntry(
                            kind="semantic",
                            modality="text",
                            contents=["Caroline went to the support group yesterday."],
                            metadata={"source_turn_ids": ["D1:3"], "source_sample_id": "conv-26"},
                        ),
                    )
                    return SearchResult(hits=[hit])
                return SearchResult(hits=[])

        store = _FactStore()
        res = await retrieval(
            store,  # type: ignore[arg-type]
            tenant_id="t",
            user_tokens=["u:alice"],
            query="When did Caroline go to the LGBTQ support group?",
            strategy="dialog_v2",
            candidate_k=5,
            topk=5,
            debug=True,
            enable_entity_route=False,
            enable_time_route=False,
        )

        evidence = res.get("evidence") or []
        assert "conv-26_D1_3" in evidence

    asyncio.run(_run())


def test_retrieval_dialog_v2_merges_logical_and_tkg_event_ids_across_routes() -> None:
    async def _run() -> None:
        class _MergeStore(_StubStoreV2):
            async def graph_search_v1(self, *, tenant_id: str, query: str, topk: int = 10, source_id=None, include_evidence: bool = True) -> dict:  # type: ignore[override]
                return {"items": [{"event_id": "tkg-ev-1", "score": 1.0, "summary": "Graph Event", "t_abs_start": "2025-01-01T00:00:00+00:00"}]}

            async def search(self, query: str, *, topk: int = 10, filters: SearchFilters | None = None, expand_graph: bool = True, threshold=None, scope=None) -> SearchResult:  # type: ignore[override]
                src = list((filters.source or []) if filters else [])
                if src == ["tkg_dialog_utterance_index_v1"]:
                    return SearchResult(
                        hits=[
                            Hit(
                                id="u1",
                                score=0.9,
                                entry=MemoryEntry(
                                    kind="semantic",
                                    modality="text",
                                    contents=["Utterance A"],
                                    metadata={"tkg_event_id": "tkg-ev-1", "event_id": "conv-26_D1_1"},
                                ),
                            )
                        ]
                    )
                return SearchResult(hits=[])

        store = _MergeStore()
        res = await retrieval(
            store,  # type: ignore[arg-type]
            tenant_id="t",
            user_tokens=["u:alice"],
            query="Ask about something",
            strategy="dialog_v2",
            candidate_k=5,
            topk=5,
            debug=True,
            enable_entity_route=False,
            enable_time_route=False,
            tkg_explain=True,
        )

        # Output should prefer the logical (benchmark-compatible) event id.
        evidence = res.get("evidence") or []
        assert "conv-26_D1_1" in evidence

        # Explain should use the TKG event id (not the logical id).
        dbg = res.get("debug", {})
        calls = dbg.get("executed_calls", [])
        explain_calls = [c for c in calls if c.get("api") == "tkg_explain_event_evidence"]
        assert explain_calls, "expected explain to run"
        # The store call records the raw graph event id.
        assert any(call.get("event_id") == "tkg-ev-1" for call in store.calls if call.get("api") == "graph_explain_event_evidence")

    asyncio.run(_run())


def test_retrieval_dialog_v2_returns_unmapped_utterance_evidence() -> None:
    async def _run() -> None:
        class _UnmappedStore(_StubStoreV2):
            async def graph_search_v1(self, *, tenant_id: str, query: str, topk: int = 10, source_id=None, include_evidence: bool = True) -> dict:  # type: ignore[override]
                return {"items": []}

            async def search(self, query: str, *, topk: int = 10, filters: SearchFilters | None = None, expand_graph: bool = True, threshold=None, scope=None) -> SearchResult:  # type: ignore[override]
                src = list((filters.source or []) if filters else [])
                if src == ["tkg_dialog_utterance_index_v1"]:
                    return SearchResult(
                        hits=[
                            Hit(
                                id="u1",
                                score=0.9,
                                entry=MemoryEntry(
                                    kind="semantic",
                                    modality="text",
                                    contents=["Utterance only evidence"],
                                    metadata={"tkg_utterance_id": "utt-1"},
                                ),
                            )
                        ]
                    )
                return SearchResult(hits=[])

        store = _UnmappedStore()
        res = await retrieval(
            store,  # type: ignore[arg-type]
            tenant_id="t",
            user_tokens=["u:alice"],
            query="Ask about unmapped evidence",
            strategy="dialog_v2",
            candidate_k=5,
            topk=3,
            debug=True,
            enable_entity_route=False,
            enable_time_route=False,
        )

        evidence_details = res.get("evidence_details") or []
        assert any(item.get("unmapped_to_event") is True for item in evidence_details)

    asyncio.run(_run())
