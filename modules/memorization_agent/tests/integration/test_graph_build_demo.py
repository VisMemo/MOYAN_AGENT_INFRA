from __future__ import annotations

import asyncio
from typing import Any, Dict, List

import os

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.application.service import MemoryService
from modules.memory.infra.inmem_vector_store import InMemVectorStore
from modules.memory.infra.inmem_graph_store import InMemGraphStore
from modules.memory.infra.audit_store import AuditStore


class _VGNode:
    def __init__(self, nid: int, ntype: str, contents: List[str], ts: float, clip: int) -> None:
        self.id = nid
        self.type = ntype
        self.embeddings: Dict[str, Any] = {}
        self.metadata = {"contents": list(contents), "timestamp": ts, "clip_id": clip}


class _VG:
    def __init__(self) -> None:
        self.nodes: Dict[int, _VGNode] = {}
        self.edges: Dict[tuple[int, int], float] = {}
        self.event_sequence_by_clip: Dict[int, List[int]] = {}


def _build_demo_vg() -> _VG:
    vg = _VG()
    vg.nodes[1] = _VGNode(1, "episodic", ["早上 做饭"], ts=1.0, clip=1)
    vg.nodes[2] = _VGNode(2, "img", ["frame://kitchen"], ts=1.0, clip=1)
    vg.nodes[3] = _VGNode(3, "voice", ["我在做饭"], ts=1.1, clip=1)
    vg.nodes[4] = _VGNode(4, "episodic", ["晚上 看电影"], ts=10.0, clip=1)
    # text -> img/voice edges
    vg.edges[(1, 2)] = 1.0
    vg.edges[(1, 3)] = 1.0
    # temporal sequence for same clip
    vg.event_sequence_by_clip[1] = [1, 4]
    return vg


def test_graph_build_demo_flow(monkeypatch):
    # avoid remote model loading / network
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    monkeypatch.setenv("NO_PROXY", "*")
    os.environ.setdefault("MPLCONFIGDIR", ".cache/mpl")

    minimal_cfg: Dict[str, Any] = {"memory": {}}
    monkeypatch.setattr("modules.memory.application.config.load_memory_config", lambda: minimal_cfg)
    monkeypatch.setattr("modules.memorization_agent.application.videograph_to_memory.load_memory_config", lambda: minimal_cfg)
    # shrink expected embedding dims in MemoryService to avoid vector_dim_too_small during demo
    small_emb_cfg = {"memory": {"vector_store": {"embedding": {"dim": 3, "image": {"dim": 3}, "audio": {"dim": 3}}}}}
    monkeypatch.setattr(
        "modules.memory.application.service.MemoryService._get_cached_config",
        lambda self: small_emb_cfg,
    )

    vg = _build_demo_vg()
    mapper = VideoGraphMapper()
    # use lightweight embedders to avoid heavy model loads
    mapper._text_embed = lambda _txt: [0.1, 0.2, 0.3]
    mapper._img_embed = lambda _img: [0.05, 0.05, 0.05]
    mapper._audio_embed = lambda _txt: [0.3, 0.1, 0.0]

    defaults = {"user_id": ["u-1"], "memory_domain": "demo", "run_id": "run-demo"}
    entries, edges = mapper.map(vg, defaults=defaults)

    vec = InMemVectorStore({})
    gra = InMemGraphStore({})
    aud = AuditStore()
    svc = MemoryService(vec, gra, aud)

    async def _run():
        await svc.write(entries, edges)
        stored = vec.dump()
        assert stored, "vector store should contain written entries"
        for e in stored.values():
            md = e.metadata
            assert md.get("memory_domain") == "demo"
            assert md.get("run_id") == "run-demo"
            assert "u-1" in (md.get("user_id") or [])
        g_edges = gra.dump_edges()
        whitelist = {"appears_in", "said_by", "describes", "temporal_next", "co_occurs", "located_in", "executed"}
        rels = {rel for _, _, rel, _ in g_edges}
        assert rels, "graph should contain edges"
        assert rels.issubset(whitelist)
        assert {"appears_in", "said_by", "temporal_next"}.issubset(rels)

    asyncio.run(_run())
