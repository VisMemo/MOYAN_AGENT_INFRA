from __future__ import annotations

import asyncio
import os
import socket
import threading
import time
from pathlib import Path
from typing import Any, Dict, List

import httpx
import pytest
import requests
import uvicorn
from neo4j import GraphDatabase  # type: ignore

from modules.memorization_agent.application import operators
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application.videograph_to_memory import VideoGraphMapper
from modules.memorization_agent.adapters.memory_adapter import MemoryAdapter


def _env_enabled(name: str) -> bool:
    return str(os.getenv(name, "")).lower() in {"1", "true", "yes", "on"}


def _pick_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_qdrant_ready(timeout_s: float = 30.0) -> None:
    host = os.getenv("QDRANT_HOST", "127.0.0.1")
    port = os.getenv("QDRANT_PORT", "6333")
    base = f"http://{host}:{port}"
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            # Ignore proxy/env quirks in local shells; CI has no proxy anyway.
            with httpx.Client(trust_env=False, timeout=1.0) as client:
                r = client.get(f"{base}/healthz")
            if r.status_code in (200, 204):
                return
        except Exception:
            pass
        time.sleep(0.2)
    pytest.skip("qdrant not ready")


def _wait_neo4j_ready(timeout_s: float = 30.0) -> None:
    uri = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    pwd = os.getenv("NEO4J_PASSWORD", "password")
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            drv = GraphDatabase.driver(uri, auth=(user, pwd))
            with drv.session() as sess:
                sess.run("RETURN 1").single()
            drv.close()
            return
        except Exception:
            try:
                drv.close()  # type: ignore[has-type]
            except Exception:
                pass
        time.sleep(0.5)
    pytest.skip("neo4j not ready")


@pytest.fixture(scope="session")
def memory_http_base_url() -> str:
    if not _env_enabled("RUN_REAL_BACKENDS_E2E"):
        pytest.skip("RUN_REAL_BACKENDS_E2E!=1; skipping real-backend e2e")

    # Preflight real backends so Memory app import won't hang on schema init.
    _wait_qdrant_ready()
    _wait_neo4j_ready()

    from modules.memory.api import server as mem_server

    port = _pick_free_port()
    cfg = uvicorn.Config(mem_server.app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(cfg)
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()

    deadline = time.time() + 120.0
    base_url = f"http://127.0.0.1:{port}"
    # First wait for TCP port to open (health may be slow if stores warming up).
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.5):
                break
        except Exception:
            time.sleep(0.2)
    else:
        server.should_exit = True
        pytest.skip("memory http server not ready")

    # Best-effort health probe; ignore timeouts/errors after port is open.
    try:
        with httpx.Client(trust_env=False, timeout=1.0) as client:
            client.get(f"{base_url}/health")
    except Exception:
        pass

    yield base_url

    server.should_exit = True
    thread.join(timeout=5)


@pytest.mark.integration
def test_e2e_real_backends_with_stub_ops(monkeypatch, tmp_path: Path, memory_http_base_url: str):
    """Real Qdrant + Neo4j + Memory HTTP, with lightweight stub ops/embeddings for CI determinism."""

    video_path = Path("demo/data/Jian.mp4")
    if not video_path.exists():
        pytest.skip("demo/data/Jian.mp4 not present; skip real-backend e2e")

    # Offline-friendly
    monkeypatch.setenv("HF_HUB_OFFLINE", "1")
    monkeypatch.setenv("TRANSFORMERS_OFFLINE", "1")
    monkeypatch.setenv("NO_PROXY", "*")

    # Fresh operator registry for this test
    operators.clear_operators()

    class FakeVideoGraph:
        """Minimal VideoGraph surface for mapper tests.

        Avoids importing heavy CV/ML deps (cv2/sklearn) that may be NumPy-ABI incompatible locally.
        """

        class Node:
            def __init__(self, node_id: int, node_type: str, payload: Dict[str, Any]):
                self.id = node_id
                self.type = node_type
                self.embeddings = list(payload.get("embeddings") or [])
                self.metadata = dict(payload)
                self.contents = list(payload.get("contents") or [])

        def __init__(self) -> None:
            self.nodes: Dict[int, FakeVideoGraph.Node] = {}
            self.edges: Dict[tuple[int, int], float] = {}
            self.next_node_id = 0

        def _add_node(self, node_type: str, payload: Dict[str, Any]) -> int:
            nid = self.next_node_id
            self.next_node_id += 1
            self.nodes[nid] = FakeVideoGraph.Node(nid, node_type, payload)
            return nid

        def add_img_node(self, payload: Dict[str, Any]) -> int:
            return self._add_node("img", payload)

        def add_voice_node(self, payload: Dict[str, Any]) -> int:
            return self._add_node("voice", payload)

        def add_semantic_node(self, payload: Dict[str, Any]) -> int:
            return self._add_node("semantic", payload)

        def add_episodic_node(self, payload: Dict[str, Any]) -> int:
            return self._add_node("episodic", payload)

        def add_edge(self, src: int, dst: int, weight: float = 1.0) -> None:
            self.edges[(src, dst)] = float(weight)

    def _vision_op(ctx: Dict[str, Any]) -> Dict[str, Any]:
        vg = ctx.get("vg") or FakeVideoGraph()
        ctx["vg"] = vg
        face_id = vg.add_img_node({"contents": ["face_jian"], "embeddings": []})
        voice_id = vg.add_voice_node({"contents": ["voice_jian"], "embeddings": []})
        scene_id = vg.add_semantic_node({"contents": ["客厅"], "entity_type": "scene", "scene": "living_room", "clip_id": 0})
        obj_id = vg.add_semantic_node({"contents": ["沙发"], "entity_type": "object", "clip_id": 0})
        return {
            "id2faces": {face_id: [{"matched_node": face_id, "frame_id": 0}]},
            "semantic_nodes": [
                {"node_id": scene_id, "clip_id": 0},
                {"node_id": obj_id, "clip_id": 0},
            ],
        }

    def _audio_op(ctx: Dict[str, Any]) -> Dict[str, Any]:
        vg = ctx.get("vg")
        if vg is None:
            vg = FakeVideoGraph()
            ctx["vg"] = vg
        voice_ids = [nid for nid, n in vg.nodes.items() if getattr(n, "type", None) == "voice"]
        if not voice_ids:
            voice_ids = [vg.add_voice_node({"contents": ["voice_jian"], "embeddings": []})]
        vid = voice_ids[0]
        return {"id2audios": {vid: [{"matched_node": vid, "start_time": "00:00", "end_time": "00:02", "asr": "你好"}]}}

    operators.register_operator("vision", _vision_op)
    operators.register_operator("audio", _audio_op)

    mapper = VideoGraphMapper()
    mapper._text_embed = lambda _txt: [0.0] * 768
    mapper._img_embed = lambda _img: [0.0] * 512
    mapper._audio_embed = lambda _aud: [0.0] * 192

    defaults = {"tenant_id": "t-real", "user_id": ["u-real"], "memory_domain": "demo", "run_id": "run-real"}

    async def _write_memory(ctx: Dict[str, Any]) -> Dict[str, Any]:
        vg = ctx["vg"]
        epis = [nid for nid, n in vg.nodes.items() if getattr(n, "type", None) == "episodic"]
        sems = [(nid, n) for nid, n in vg.nodes.items() if getattr(n, "type", None) == "semantic"]
        faces = [nid for nid, n in vg.nodes.items() if getattr(n, "type", None) == "img"]
        voices = [nid for nid, n in vg.nodes.items() if getattr(n, "type", None) == "voice"]
        for e in epis:
            for sid, s in sems:
                clip_e = (getattr(vg.nodes[e], "metadata", {}) or {}).get("clip_id")
                clip_s = (getattr(s, "metadata", {}) or {}).get("clip_id")
                if clip_s is not None and clip_e is not None and int(clip_s) != int(clip_e):
                    continue
                vg.add_edge(e, sid)
        for v in voices:
            for f in faces:
                vg.add_edge(v, f)
        entries, edges = mapper.map(vg, defaults=defaults)
        adapter = MemoryAdapter(mode="http", base_url=memory_http_base_url)
        adapter.set_routing_headers(
            {
                "X-Tenant-ID": "t-real",
                "X-Run-ID": "run-real",
                "X-User-ID": "u-real",
                "X-Memory-Domain": "demo",
            }
        )
        await adapter.write(entries, edges)
        return {"written": len(entries), "edges": edges}

    def _report(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {"ok": True, "written": ctx["results"]["write_memory"]["written"]}

    def _probe_stub(ctx: Dict[str, Any]) -> Dict[str, Any]:
        # Minimal metadata; no cv2/ffprobe imports.
        return {"video_path": ctx["video_path"], "meta": {"duration": 1.0}}

    def _slice_stub(ctx: Dict[str, Any]) -> Dict[str, Any]:
        # Provide empty segments to satisfy downstream logic.
        return {"slice": {"segments": []}}

    def _vision_stub(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return _vision_op(ctx)

    def _audio_stub(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return _audio_op(ctx)

    def _fusion_stub(ctx: Dict[str, Any]) -> Dict[str, Any]:
        return {}

    try:
        # Run stubs sequentially to surface real exceptions (avoid orchestrator swallow).
        ctx: Dict[str, Any] = {"video_path": str(video_path), "routing_ctx": defaults, "vg": FakeVideoGraph()}
        _probe_stub(ctx)
        _slice_stub(ctx)
        _vision_stub(ctx)
        _audio_stub(ctx)
        _fusion_stub(ctx)
        wr = asyncio.run(_write_memory(ctx))
        res = {"ok": True, "results": {"write_memory": wr}}

        edges: List[Any] = res["results"]["write_memory"]["edges"]
        rels = {ed.rel_type for ed in edges}
        assert {"appears_in", "said_by", "located_in", "describes"}.intersection(rels)

        # Qdrant should have at least one point in text collection
        q_host = os.getenv("QDRANT_HOST", "127.0.0.1")
        q_port = os.getenv("QDRANT_PORT", "6333")
        coll = "memory_text"
        scroll_url = f"http://{q_host}:{q_port}/collections/{coll}/points/scroll"
        r = requests.post(scroll_url, json={"limit": 1, "with_payload": True}, timeout=5.0)
        assert r.status_code == 200
        pts = (r.json().get("result") or {}).get("points") or []
        assert pts, "expected qdrant points after write"

        # Neo4j should contain nodes and edges after upsert
        n_uri = os.getenv("NEO4J_URI", "bolt://127.0.0.1:7687")
        n_user = os.getenv("NEO4J_USER", "neo4j")
        n_pass = os.getenv("NEO4J_PASSWORD", "password")
        drv = GraphDatabase.driver(n_uri, auth=(n_user, n_pass))
        try:
            with drv.session() as sess:
                c_nodes = sess.run("MATCH (n) RETURN count(n) AS c").single()["c"]
                assert int(c_nodes) > 0
                c_rels = sess.run("MATCH ()-[r]->() RETURN count(r) AS c").single()["c"]
                assert int(c_rels) > 0
        finally:
            drv.close()
    finally:
        operators.clear_operators()
