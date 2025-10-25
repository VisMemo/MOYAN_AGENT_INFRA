from __future__ import annotations

import asyncio
from typing import Any, Dict, List

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memory.contracts.memory_models import MemoryEntry


class DummyMemAdapter:
    def __init__(self):
        self.written_entries: List[Any] = []
        self.updated: List[Dict[str, Any]] = []

    async def write(self, entries: List[Any], edges: List[Any]) -> Dict[str, Any]:
        self.written_entries = list(entries)
        return {"version": "v", "count": len(entries)}

    async def update(self, memory_id: str, patch: Dict[str, Any], *, reason: str | None = None, confirm: bool | None = None) -> Dict[str, Any]:
        self.updated.append({"id": memory_id, "patch": patch, "reason": reason})
        return {"ok": True, "version": "v2"}


class FakeLLMDecider:
    def decide_batch(self, existing_entries: List[Any], new_entries: List[Any], routing_ctx: Dict[str, Any] | None = None) -> List[Dict[str, Any]]:
        suggs: List[Dict[str, Any]] = []
        if not new_entries:
            return []
        # 选第一条 new 做 UPDATE 指向历史 HIST1
        ne = new_entries[0]
        suggs.append({
            "new_id": ne.id,
            "action": "UPDATE",
            "target_id": "HIST1",
            "score": 0.95,
            "reason": "high similarity",
        })
        return suggs


def test_llm_decider_suggestions_applied_and_update_sent():
    # routing & merge policy
    rctx = {
        "user_id": ["u"],
        "memory_domain": "work",
        "run_id": "r",
        "merge_policy": {"mode": "llm", "auto_apply_update": True},
        "memory_mode": "local",
    }
    # ctx with semantic_memories to produce one new entry
    ctx: Dict[str, Any] = {"routing_ctx": rctx, "semantic_memories": ["NewFact"]}
    # existing entries include HIST1 (target)
    hist = MemoryEntry(id="HIST1", kind="semantic", modality="text", contents=["OldFact"], metadata={"user_id": ["u"], "memory_domain": "work"})
    ctx["existing_entries"] = [hist]
    # inject dummy memory adapter and fake decider
    mem = DummyMemAdapter()
    ctx["memory_adapter"] = mem
    ctx["merge_decider"] = FakeLLMDecider()

    # run step_write_memory
    res = asyncio.run(steps.step_write_memory(ctx))
    # auto-apply update should result in one update call using NewFact as contents
    assert any(u["id"] == "HIST1" and (u["patch"].get("contents") == ["NewFact"]) for u in mem.updated)
    # The new entry should have been folded and not written (count 0 or does not contain 'NewFact')
    assert all((e.contents or []) != ["NewFact"] for e in mem.written_entries)
    # suggestions should include our UPDATE
    assert any(s.get("action") == "UPDATE" for s in res[1].get("merge_suggestions", []))
