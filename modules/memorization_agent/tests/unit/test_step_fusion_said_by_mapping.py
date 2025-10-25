from __future__ import annotations

from modules.memorization_agent.application import pipeline_steps as steps
from modules.memorization_agent.ops.videograph import VideoGraph


def test_step_fusion_links_voice_to_episodic():
    # minimal ctx with segments and a voice node/audio aligned to a segment time window
    ctx = {
        "video_path": "/tmp/dummy.mp4",
        "routing_ctx": {},
        "slice": {
            "segments": [
                {"index": 0, "start": 0.0, "end": 10.0, "frame_start": 0, "frame_end": 1, "frame_count": 2}
            ]
        },
        "vision": {},
        "audio": {
            "id2audios": {
                100: [
                    {"start_time": "00:01", "end_time": "00:03", "asr": "hello", "matched_node": 100}
                ]
            }
        },
    }

    # provide a VG with a pre-created voice node id=100
    vg = VideoGraph()
    n = vg.Node(100, 'voice')
    n.metadata = {"contents": ["hello"]}
    n.embeddings = [[0.1, 0.2, 0.3]]
    vg.nodes[100] = n
    vg.next_node_id = 101
    ctx["vg"] = vg

    fus = steps.step_fusion(ctx)
    assert fus.get("voice_links", 0) >= 1
    # verify an edge exists from an episodic node to voice node 100
    epid_nodes = [nid for nid, node in vg.nodes.items() if getattr(node, 'type', None) == 'episodic']
    assert len(epid_nodes) >= 1
    linked = any(((e, 100) in vg.edges) for e in epid_nodes)
    assert linked
