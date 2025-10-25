from __future__ import annotations

import struct

from modules.memorization_agent.ops.videograph import VideoGraph


def test_voice_similarity_handles_bytes_embeddings():
    vg = VideoGraph()
    # add a voice node with float embeddings
    emb = [0.1, 0.2, 0.3, 0.4]
    nid = vg.add_voice_node({"embeddings": [emb], "contents": ["hello"]})

    # query embedding as bytes (float32 little-endian)
    q_bytes = struct.pack(f"<{len(emb)}f", *emb)
    res = vg.search_voice_nodes({"embeddings": [q_bytes]})

    assert len(res) >= 1
    # top-1 should be our node with positive score
    top_id, score = res[0]
    assert top_id == nid
    assert score > 0.5

