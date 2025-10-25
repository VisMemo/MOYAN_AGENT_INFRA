from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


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
        self.character_mappings = {}


def test_img_voice_nodes_receive_character_id_from_vg_mapping():
    vg = _VG()
    vg.nodes[1] = _VGNode(1, "img", contents=["<face_1>"])  # should match Alice
    vg.nodes[2] = _VGNode(2, "voice", contents=["hi <voice_2>"])  # should match Bob
    vg.character_mappings = {
        "Alice": ["face_1"],
        "Bob": ["voice_2"],
    }

    mapper = VideoGraphMapper()
    entries, edges = mapper.map(vg, defaults={"user_id": ["u"], "memory_domain": "home", "run_id": "r1"})
    # find img/audio entries
    img = next(e for e in entries if e.modality == "image")
    aud = next(e for e in entries if e.modality == "audio")
    assert img.metadata.get("character_id") == "Alice"
    assert aud.metadata.get("character_id") == "Bob"

