from __future__ import annotations

import struct
from typing import Any, Dict

import pytest

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


class _Node:
    def __init__(self, ntype: str, contents: list[str] | None = None, embeddings: Any | None = None):
        self.type = ntype
        self.metadata: Dict[str, Any] = {"contents": contents or []}
        self.embeddings = embeddings


class _VG:
    def __init__(self, nodes: Dict[int, _Node]):
        self.nodes = nodes


@pytest.mark.asyncio
async def test_vectors_passthrough_image_and_audio():
    # image node with list-of-floats embeddings
    img_emb = [0.1, 0.2, 0.3, 0.4]
    n_img = _Node("img", contents=["<face_1>"], embeddings=[img_emb])

    # audio node with bytes embeddings (packed float32)
    aud_vec = [0.5, 0.6, 0.7]
    aud_bytes = struct.pack(f"<{len(aud_vec)}f", *aud_vec)
    n_aud = _Node("voice", contents=["hello"], embeddings=[aud_bytes])

    vg = _VG({0: n_img, 1: n_aud})

    mapper = VideoGraphMapper()
    entries, edges = mapper.map(vg, defaults={"user_id": ["u1"], "memory_domain": "home", "run_id": "r1"})

    # Expect two entries with vectors attached
    mods = {e.modality: e for e in entries if e.modality in ("image", "audio")}
    assert "image" in mods and "audio" in mods

    e_img = mods["image"]
    assert isinstance(e_img.vectors, dict)
    # Production mapper uses "face" for identity embeddings, and "clip_image" for CLIP-aligned vectors.
    assert "face" in e_img.vectors
    assert e_img.vectors["face"] == pytest.approx(img_emb)

    e_aud = mods["audio"]
    assert isinstance(e_aud.vectors, dict)
    assert "audio" in e_aud.vectors
    assert e_aud.vectors["audio"] == pytest.approx(aud_vec)
