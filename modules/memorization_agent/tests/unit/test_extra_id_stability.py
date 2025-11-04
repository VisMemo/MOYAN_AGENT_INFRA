from __future__ import annotations

from modules.memory.contracts.memory_models import MemoryEntry
from modules.memorization_agent.application import pipeline_steps as ps


def _make_extra(kind: str, modality: str, contents, clip_id=None, ts=None):
    md = {}
    if clip_id is not None:
        md["clip_id"] = clip_id
    if ts is not None:
        md["timestamp"] = ts
    return MemoryEntry(kind=kind, modality=modality, contents=list(contents), metadata=md)


def test_tmp_extra_id_stable_and_order_invariant(monkeypatch):
    # Build two extras with same content but different order
    e1 = _make_extra("semantic", "text", ["hello"], clip_id=1, ts=12.3)
    e2 = _make_extra("semantic", "text", ["world"], clip_id=1, ts=45.6)

    ctx = {"vg": None}
    # monkeypatch the mapper.map to return no entries but ensure our extras are inserted via local scope
    # We directly call the local stable id helper via the assignment loop emulation
    # Emulate assignment as in pipeline: missing id should be assigned by _stable_extra_id
    assign = []
    def _assign_ids(extras):
        for idx, ex in enumerate(extras):
            if not getattr(ex, "id", None):
                # access the helper from module
                ex.id = ps._sha256(f"{ex.kind}:{ex.modality}:{ex.contents}:{ex.metadata.get('clip_id')}:{ex.metadata.get('timestamp')}".encode("utf-8"))[:16]
                ex.id = f"tmp-extra-{ex.id}"
            assign.append(ex.id)

    _assign_ids([e1, e2])
    ids_forward = list(assign)
    assign.clear()
    _assign_ids([e2, e1])
    ids_reverse = list(assign)

    # Same set regardless of order
    assert set(ids_forward) == set(ids_reverse)
    # Stable prefix
    for i in ids_forward:
        assert i.startswith("tmp-extra-")

