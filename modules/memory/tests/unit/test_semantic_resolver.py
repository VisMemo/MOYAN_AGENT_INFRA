import os
import pytest

from modules.memory.application.semantic_resolver import SemanticResolver


class _GraphStub:
    def __init__(self) -> None:
        self.search_items = []
        self.events = []
        self.entity_hits = []
        self.entity_hits_by_name = {}
        self.entity_details = []

    async def search_events_v1(self, **_kwargs):
        return {"items": list(self.search_items)}

    async def list_events_by_ids(self, **_kwargs):
        return list(self.events)

    async def resolve_entities(self, **_kwargs):
        name = str(_kwargs.get("name") or "").strip()
        if name and name in self.entity_hits_by_name:
            return list(self.entity_hits_by_name.get(name) or [])
        return list(self.entity_hits)

    async def list_entities_by_ids(self, **_kwargs):
        return list(self.entity_details)


@pytest.mark.asyncio
async def test_semantic_resolver_graph_first_wins():
    graph = _GraphStub()
    graph.search_items = [{"event_id": "e1"}]
    graph.events = [{"id": "e1"}]
    called = {"count": 0}

    async def _semantic_candidates(**_kwargs):
        called["count"] += 1
        return ["e2"], {"mode": "semantic_search", "resolved_id": "e2", "candidates": ["e2"]}, {}

    resolver = SemanticResolver(graph_svc=graph, semantic_event_candidates=_semantic_candidates)
    resolved, resolution = await resolver.resolve_event_id(
        tenant_id="t1",
        event_id=None,
        event_text="demo",
        user_tokens=["u:1"],
        memory_domain="dialog",
        complex_search=True,
        topk=5,
    )

    assert resolved == "e1"
    assert resolution.get("mode") == "graph_search"
    assert called["count"] == 0


@pytest.mark.asyncio
async def test_semantic_resolver_fallback_to_semantic():
    graph = _GraphStub()
    graph.search_items = []
    graph.events = [{"id": "e2"}]

    async def _semantic_candidates(**_kwargs):
        return ["e2"], {"mode": "semantic_search", "resolved_id": "e2", "candidates": ["e2"]}, {}

    resolver = SemanticResolver(graph_svc=graph, semantic_event_candidates=_semantic_candidates)
    resolved, resolution = await resolver.resolve_event_id(
        tenant_id="t1",
        event_id=None,
        event_text="demo",
        user_tokens=["u:1"],
        memory_domain="dialog",
        complex_search=True,
        topk=5,
    )

    assert resolved == "e2"
    assert resolution.get("fallback_from") == "graph_search"


@pytest.mark.asyncio
async def test_semantic_resolver_entity_fallback():
    graph = _GraphStub()
    graph.entity_hits = []
    graph.events = [{"entity_ids": ["ent1", "ent2"]}]
    graph.entity_details = [{"id": "ent1", "name": "Alice"}, {"id": "ent2", "name": "Bob"}]

    async def _semantic_candidates(**_kwargs):
        return ["ev1"], {"mode": "semantic_search", "resolved_id": "ev1", "candidates": ["ev1"]}, {}

    resolver = SemanticResolver(graph_svc=graph, semantic_event_candidates=_semantic_candidates)
    resolved, resolution = await resolver.resolve_entity_id(
        tenant_id="t1",
        entity_id=None,
        entity_text="Alice",
        user_tokens=["u:1"],
        memory_domain="dialog",
        complex_search=True,
        topk=3,
    )

    assert resolved == "ent1"
    assert resolution.get("candidates")[0]["entity_id"] == "ent1"


@pytest.mark.asyncio
async def test_semantic_resolver_entity_extracted_candidate():
    os.environ["MEMORY_ENTITY_TEXT_EXTRACT_ENABLED"] = "1"
    graph = _GraphStub()
    graph.entity_hits = []
    graph.entity_hits_by_name = {
        "Caroline": [{"entity_id": "ent9"}],
    }

    async def _semantic_candidates(**_kwargs):
        return [], {"mode": "semantic_search", "resolved_id": None, "candidates": []}, {}

    resolver = SemanticResolver(graph_svc=graph, semantic_event_candidates=_semantic_candidates)
    resolved, resolution = await resolver.resolve_entity_id(
        tenant_id="t1",
        entity_id=None,
        entity_text="Caroline said she will leave early today.",
        user_tokens=["u:1"],
        memory_domain="dialog",
        complex_search=False,
        topk=3,
    )

    assert resolved == "ent9"
    assert resolution.get("mode") == "entities_resolve_extracted"
