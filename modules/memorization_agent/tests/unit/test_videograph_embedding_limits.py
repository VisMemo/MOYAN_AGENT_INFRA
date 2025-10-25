from __future__ import annotations

import random

from modules.memorization_agent.ops.videograph import VideoGraph


def _rand_vec(dim: int = 8) -> list[float]:
    random.seed(42)
    return [random.random() for _ in range(dim)]


def test_add_img_node_respects_max_embeddings(monkeypatch):
    # Force small caps via constructor
    vg = VideoGraph(max_img_embeddings=5, max_audio_embeddings=7)

    imgs = {
        "embeddings": [_rand_vec() for _ in range(12)],  # > cap
        "contents": ["img_b64"] * 12,
    }
    nid = vg.add_img_node(imgs)
    assert nid in vg.nodes
    node = vg.nodes[nid]
    assert node.type == "img"
    # embeddings are capped
    assert len(node.embeddings) == 5
    # contents are not capped here (payload治理在后续层面)
    assert len(node.metadata.get("contents", [])) == 12


def test_update_node_applies_sampling_for_voice(monkeypatch):
    vg = VideoGraph(max_img_embeddings=3, max_audio_embeddings=4)
    # create voice node with fewer than cap
    nid = vg.add_voice_node({
        "embeddings": [_rand_vec() for _ in range(2)],
        "contents": ["hello", "world"],
    })
    assert len(vg.nodes[nid].embeddings) == 2

    # update with more embeddings; total exceeds cap -> sampling/truncation to 4
    ok = vg.update_node(nid, {"embeddings": [_rand_vec() for _ in range(5)], "contents": ["more"] * 5})
    assert ok is True
    assert len(vg.nodes[nid].embeddings) == 4
    # contents keep all appended values
    assert len(vg.nodes[nid].metadata.get("contents", [])) == 2 + 5

