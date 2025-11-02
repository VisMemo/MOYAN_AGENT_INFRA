from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.application.config import load_memory_config


class _VGNode:
    def __init__(self, nid: int, t: str, contents=None, timestamp=None):
        self.id = nid
        self.type = t
        self.embeddings = []
        self.metadata = {}
        if contents is not None:
            self.metadata["contents"] = list(contents)
        if timestamp is not None:
            self.metadata["timestamp"] = timestamp


class _VG:
    def __init__(self):
        self.nodes = {}
        self.edges = {}
        self.event_sequence_by_clip = {}


def test_mapper_text_nodes_have_real_or_fallback_vectors():
    # Build a minimal VideoGraph with a single episodic text node
    vg = _VG()
    vg.nodes[1] = _VGNode(1, "episodic", contents=["hello world"], timestamp=1)

    mapper = VideoGraphMapper()
    entries, _ = mapper.map(vg, defaults={"user_id": ["u1"], "memory_domain": "general", "run_id": "r1"})

    # Load expected embedding dimension from memory config
    cfg = load_memory_config()
    emb_cfg = (
        cfg.get("memory", {})
        .get("vector_store", {})
        .get("embedding", {})
        or {}
    )
    dim = int(emb_cfg.get("dim", 1536))

    # Find the text entry
    txt_entries = [e for e in entries if e.modality == "text"]
    assert txt_entries, "No text entries mapped from VG"
    e = txt_entries[0]
    vec = (e.vectors or {}).get("text")
    assert isinstance(vec, list) and len(vec) == dim
    # Ensure we did not use the old hard-coded placeholder [0.1]*dim
    assert not all(abs(float(v) - 0.1) < 1e-9 for v in vec)

