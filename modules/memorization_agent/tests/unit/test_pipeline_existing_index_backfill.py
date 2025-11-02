from __future__ import annotations

import asyncio
from typing import Any, Dict, List

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memory.contracts.memory_models import MemoryEntry


class DummyAdapter:
    def __init__(self):
        self.updates: List[Dict[str, Any]] = []

    async def write(self, entries: List[Any], edges: List[Any]) -> Dict[str, Any]:
        # pretend written
        return {"version": "v-test", "count": len(entries)}

    async def update(self, memory_id: str, patch: Dict[str, Any], *, reason: str | None = None, confirm: bool | None = None) -> Dict[str, Any]:
        v = f"v-UPDATE-{memory_id}"
        self.updates.append({"id": memory_id, "patch": patch, "version": v})
        return {"ok": True, "version": v}

    async def link(self, *args, **kwargs):
        return {"ok": False}


def test_step_write_memory_builds_existing_index_and_backfills_source(monkeypatch):
    # Stub out heavy VideoGraphMapper.map to avoid model loading
    class DummyMapper:
        @staticmethod
        def map(vg, defaults=None):  # noqa: ARG001
            return [], []
    
        @staticmethod
        def merge_in_batch(entries, edges):
            return entries, edges
    
        @staticmethod
        def merge_with_existing(entries, edges, index):  # noqa: ARG001
            return entries, edges, {}
    
        @staticmethod
        def merge_with_existing_collect_updates(entries, edges, index):
            """Mock: filter out entries matching index, return patches for matched."""
            kept = []
            id_fold = {}
            patches = {}
            
            def _norm_users(uids):
                if isinstance(uids, list):
                    return tuple(sorted([str(x) for x in uids]))
                return (str(uids),) if uids is not None else tuple()
            
            for e in entries:
                # Build key matching pipeline_steps._dedup_key_local format
                md = e.metadata or {}
                dom = md.get("memory_domain")
                run = md.get("run_id")
                ukey = _norm_users(md.get("user_id"))
                src = (md.get("source") or "").strip().lower()
                if e.modality == "text" and e.contents:
                    norm = str(e.contents[0]).strip().lower()
                    k = (e.kind, e.modality, norm, dom, run, ukey, src)
                else:
                    k = (e.kind, e.modality, tuple(e.contents or []), dom, run, ukey, src)
                
                print(f"[DUMMY] Checking entry key: {k}")
                print(f"[DUMMY] Key in index: {k in index}")
                
                # Try exact match first, then without source (for old entries missing source)
                matched_target = None
                if k in index:
                    matched_target = index[k]
                else:
                    k_no_src = k[:-1]
                    print(f"[DUMMY] Trying key without source: {k_no_src}")
                    if k_no_src in index:
                        matched_target = index[k_no_src]
                        print(f"[DUMMY] Matched via key without source!")

                if matched_target:
                    # Entry matches existing -> fold and generate patch
                    if e.id:
                        id_fold[e.id] = matched_target
                    # Generate metadata patch from new entry
                    if e.metadata:
                        patch_md = {}
                        for key in ("source", "timestamp", "clip_id"):
                            if e.metadata.get(key) is not None:
                                patch_md[key] = e.metadata[key]
                        if patch_md:
                            patches[matched_target] = {"metadata": patch_md}
                            print(f"[DUMMY] Generated patch for {matched_target}: {patch_md}")
                else:
                    kept.append(e)
            # Rewrite edges
            new_edges = []
            for ed in edges:
                src = id_fold.get(ed.src_id, ed.src_id)
                dst = id_fold.get(ed.dst_id, ed.dst_id)
                new_edges.append(type(ed)(src_id=src, dst_id=dst, rel_type=ed.rel_type, weight=ed.weight))
            return kept, new_edges, id_fold, patches
    
        _dedup_key = staticmethod(lambda e: (e.kind, e.modality, tuple(e.contents)))

    monkeypatch.setattr(steps, "VideoGraphMapper", DummyMapper)
    # Existing entry with keywords injected in contents and missing source
    old = MemoryEntry(
        id="old1",
        kind="semantic",
        modality="text",
        contents=["hello world kitchen long_shot"],
        metadata={
            "user_id": ["u1"],
            "memory_domain": "work",
            "run_id": "r1",
            "keywords_injected": True,
            "keywords": ["kitchen", "long_shot"],
        },
    )

    # Minimal VG context; ASR memory present with source intended to be 'asr'
    ctx: Dict[str, Any] = {
        "vg": None,
        "routing_ctx": {
            "user_id": ["u1"],
            "memory_domain": "work",
            "run_id": "r1",
            # 注意：这里不启用 auto_apply_update，验证 metadata_backfill 默认自动应用
            "merge_policy": {},
        },
        # no existing_index provided -> pipeline should build one from existing_entries
        "existing_entries": [old],
        "asr_memories": [{"text": "hello world", "timestamp": 0.0, "clip_id": 1}],
        "memory_adapter": DummyAdapter(),
    }

    ok, out = asyncio.get_event_loop().run_until_complete(steps.step_write_memory(ctx))
    assert ok is True
    # Debug: print what happened
    print(f"\n=== DEBUG ===")
    print(f"merge_suggestions: {out.get('merge_suggestions')}")
    print(f"written: {out.get('written')}")
    print(f"applied_versions: {out.get('applied_versions')}")
    # Adapter should have received one update to backfill missing metadata.source
    updates = ctx["memory_adapter"].updates  # type: ignore[attr-defined]
    print(f"updates received: {updates}")
    print(f"=============\n")
    assert updates, "expected metadata backfill update to be applied"
    u = updates[0]
    assert u["id"] == "old1"
    md = (u.get("patch") or {}).get("metadata") or {}
    assert md.get("source") == "asr", "source should be backfilled as 'asr'"
    # Optional helpful fields
    assert md.get("clip_id") == 1
    assert md.get("timestamp") == 0.0
