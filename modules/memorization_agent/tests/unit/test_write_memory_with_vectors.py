from __future__ import annotations

import struct
import asyncio
from typing import Any, Dict, List

import pytest

from modules.memorization_agent.application import pipeline_steps as steps


class _VG:
    def __init__(self):
        # two nodes: image and voice with embeddings
        self.nodes: Dict[int, Any] = {}
        class _N:
            pass
        n0 = _N(); n0.type = "img"; n0.metadata = {"contents": ["data:image/jpeg;base64,/9j/AAAA"]}; n0.embeddings = [[0.1, 0.2, 0.3]]
        vec = [0.5, 0.6, 0.7, 0.8]
        n1 = _N(); n1.type = "voice"; n1.metadata = {"contents": ["hello"]}; n1.embeddings = [struct.pack(f"<{len(vec)}f", *vec)]
        self.nodes[0] = n0
        self.nodes[1] = n1


@pytest.mark.asyncio
async def test_step_write_memory_attaches_vectors(mock_memory_adapter):
    ctx: Dict[str, Any] = {
        "video_path": "/tmp/dummy.mp4",
        "vg": _VG(),
        "routing_ctx": {"user_id": ["u"], "memory_domain": "home", "run_id": "r"},
        # inject dummy adapter to avoid real backend
        "memory_adapter": mock_memory_adapter,
    }
    ok, summary = await steps.step_write_memory(ctx)
    assert ok is True
    dm = ctx["memory_adapter"]
    # Ensure at least one image and one audio entry carry vectors
    mods = {e.modality: e for e in dm.entries if e.modality in ("image", "audio")}
    assert "image" in mods and "audio" in mods
    assert isinstance(mods["image"].vectors, dict) and "face" in mods["image"].vectors
    assert isinstance(mods["audio"].vectors, dict) and "audio" in mods["audio"].vectors
