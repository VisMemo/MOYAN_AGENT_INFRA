from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memory.application.config import load_memory_config


class _VGNode:
    def __init__(self, nid: int, t: str, contents=None):
        self.id = nid
        self.type = t
        self.embeddings = []
        self.metadata = {}
        if contents is not None:
            self.metadata["contents"] = list(contents)


class _VG:
    def __init__(self):
        self.nodes = {}
        self.edges = {}
        self.event_sequence_by_clip = {}


def _dims_from_config():
    cfg = load_memory_config()
    emb = (
        cfg.get("memory", {})
        .get("vector_store", {})
        .get("embedding", {})
        or {}
    )
    img_dim = int((emb.get("image") or {}).get("dim", 512))
    aud_dim = int((emb.get("audio") or {}).get("dim", 192))
    return img_dim, aud_dim


def test_mapper_image_and_audio_vectors_generated_when_missing():
    img_dim, aud_dim = _dims_from_config()

    vg = _VG()
    # image node without embeddings but with contents (not necessarily real base64; embedder will fallback)
    vg.nodes[1] = _VGNode(1, "img", contents=["fake_image_payload_base64_or_text"])
    # voice node without embeddings but with ASR contents
    vg.nodes[2] = _VGNode(2, "voice", contents=["hello world audio text"])

    mapper = VideoGraphMapper()
    entries, _ = mapper.map(vg, defaults={"user_id": ["u"], "memory_domain": "g", "run_id": "r"})

    img_entries = [e for e in entries if e.modality == "image"]
    aud_entries = [e for e in entries if e.modality == "audio"]

    assert img_entries and aud_entries

    # Production mapper uses CLIP-aligned image vectors under "clip_image".
    ivec = (img_entries[0].vectors or {}).get("clip_image")
    avec = (aud_entries[0].vectors or {}).get("audio")

    assert isinstance(ivec, list) and len(ivec) == img_dim
    assert isinstance(avec, list) and len(avec) == aud_dim
