from __future__ import annotations

from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper


class _VGNode:
    def __init__(self, nid: int, t: str, contents=None, timestamp=None, device=None):
        self.id = nid
        self.type = t
        self.embeddings = []
        self.metadata = {}
        if contents is not None:
            self.metadata["contents"] = list(contents)
        if timestamp is not None:
            self.metadata["timestamp"] = timestamp
        if device is not None:
            self.metadata["device"] = device


class _VG:
    def __init__(self):
        self.nodes = {}
        self.edges = {}
        self.event_sequence_by_clip = {}


def test_device_entity_and_executed_edge():
    vg = _VG()
    # episodic event that records a device
    vg.nodes[1] = _VGNode(1, "episodic", contents=["user taps screen"], timestamp=1, device="phone")

    mapper = VideoGraphMapper()
    defaults = {"user_id": ["u1"], "memory_domain": "work", "run_id": "r1"}
    entries, edges = mapper.map(vg, defaults=defaults)

    # expect a structured device entity
    dev_entries = [e for e in entries if e.modality == "structured" and e.metadata.get("entity_type") == "device"]
    assert len(dev_entries) == 1 and dev_entries[0].contents and dev_entries[0].contents[0] == "phone"

    # and an executed edge from episodic event to device entity
    dev_id = dev_entries[0].id
    executed_edges = [ed for ed in edges if ed.rel_type == "executed" and ed.dst_id == dev_id]
    assert len(executed_edges) >= 1

