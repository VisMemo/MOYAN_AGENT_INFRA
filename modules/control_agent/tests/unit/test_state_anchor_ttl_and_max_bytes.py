from __future__ import annotations


def test_anchor_ttl_and_max_bytes() -> None:
    from control_agent.application.context.builder import ContextBuilder
    from control_agent.application.context.state_anchor import StateAnchor
    from control_agent.ports.memory_port import MemoryPort, SearchFilters, SearchResult
    import json, time

    class DummyMem(MemoryPort):  # type: ignore[misc]
        async def search(self, query, *, topk=10, filters: SearchFilters | None = None, expand_graph=True, threshold=None):  # noqa: ANN001,E501
            return SearchResult(hits=[], neighbors={}, hints="", trace={})

        async def write(self, entries, links=None, *, upsert: bool = True):
            return "v1"

        async def update(self, entries):
            return "v1"

        async def delete(self, entry_ids):
            return "v1"

        async def link(self, edges):
            return "v1"

    b = ContextBuilder()
    # expired anchor should not inject
    b.anchor_ttl_sec = 0
    b.anchors.set("home", {"big": "x" * 5000}, created_at=time.time() - 9999)
    import asyncio
    msgs = asyncio.get_event_loop().run_until_complete(
        b.build(intent_text="x", user_id=["u"], memory_port=DummyMem(), agent_domain="home")
    )
    # no state_anchor card should be present when expired
    def is_anchor(m):
        if m.get("role") != "system":
            return False
        c = m.get("content")
        if not isinstance(c, str) or not c.startswith("{"):
            return False
        try:
            obj = json.loads(c)
            return "state_anchor" in obj
        except Exception:
            return False
    assert not any(is_anchor(m) for m in msgs)

    # valid anchor with small max_bytes should produce trimmed JSON <= max_bytes
    b.anchor_ttl_sec = 3600
    b.anchor_max_bytes = 256
    b.anchors.set("home", {"last_plan": [{"name": "n", "target": "t"}] * 20, "last_results": [{"id": "a1", "status": "success"}] * 20})
    msgs2 = asyncio.get_event_loop().run_until_complete(
        b.build(intent_text="x", user_id=["u"], memory_port=DummyMem(), agent_domain="home")
    )
    sys_cards = []
    for m in msgs2:
        if m.get("role") != "system":
            continue
        c = m.get("content")
        if not isinstance(c, str) or not c.startswith("{"):
            continue
        try:
            obj = json.loads(c)
            if "state_anchor" in obj:
                sys_cards.append(m)
        except Exception:
            pass
    assert sys_cards, "no system JSON card injected"
    assert max(len(m["content"].encode("utf-8")) for m in sys_cards) <= 256
    # card should be valid json
    json.loads(sys_cards[0]["content"])
