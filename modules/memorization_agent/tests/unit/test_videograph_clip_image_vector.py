from __future__ import annotations

import base64
from io import BytesIO

from PIL import Image

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.application.config import load_memory_config


class _VGNode:
    def __init__(self, nid: int, t: str, contents=None, embeddings=None):
        self.id = nid
        self.type = t
        self.embeddings = embeddings or []
        self.metadata = {}
        if contents is not None:
            self.metadata["contents"] = list(contents)


class _VG:
    def __init__(self):
        self.nodes = {}
        self.edges = {}
        self.event_sequence_by_clip = {}


def _b64_solid_img(w: int = 16, h: int = 16, color=(128, 200, 50)) -> str:
    img = Image.new("RGB", (w, h), color)
    buf = BytesIO()
    img.save(buf, format="JPEG")
    return base64.b64encode(buf.getvalue()).decode("utf-8")


def test_mapper_image_nodes_have_clip_image_vectors():
    cfg = load_memory_config()
    clip_dim = int(((cfg.get("memory", {}) or {}).get("vector_store", {}) or {}).get("embedding", {}).get("clip_image", {}).get("dim", 512))

    vg = _VG()
    # image node (face) with base64 contents to allow CLIP embedding; embeddings left empty to force embed path
    vg.nodes[1] = _VGNode(1, "img", contents=[_b64_solid_img()])

    mapper = VideoGraphMapper()
    entries, _ = mapper.map(vg, defaults={"user_id": ["u"], "memory_domain": "g", "run_id": "r"})

    img_entries = [e for e in entries if e.modality == "image"]
    assert img_entries, "expected at least one image entry"
    vec = (img_entries[0].vectors or {}).get("clip_image")
    assert isinstance(vec, list) and len(vec) == clip_dim

