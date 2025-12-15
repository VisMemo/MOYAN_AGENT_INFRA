from __future__ import annotations

"""
Utility runner to execute the memorization pipeline on the Jian demo video with a local SGLang VLM.
It uses the same DAG steps as production, persists graph/VLM artifacts under `.artifacts/memorization`,
and keeps all storage in-memory (no external Memory API required).
"""

import asyncio
import os
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, Optional

import requests

from modules.memorization_agent.application.llm_provider import M3StyleLLMProvider
from modules.memorization_agent.application.orchestrator import Orchestrator, OrchestratorConfig
from modules.memorization_agent.application.pipeline_steps import (
    step_audio,
    step_build_graph,
    step_fusion,
    step_probe,
    step_report,
    step_semantic_enhance,
    step_slice,
    step_vision,
    step_write_memory,
)
from modules.memorization_agent.application.services import persist_stage_artifact


DEFAULT_SGLANG_BASE = os.getenv("SGLANG_BASE_URL", "http://localhost:30000")
DEFAULT_SGLANG_MODEL = os.getenv("SGLANG_MODEL", "Qwen/Qwen3-VL-2B-Instruct")


@dataclass
class PipelineArtifacts:
    graph_path: Path
    vlm_path: Optional[Path]
    run_dir: Path


class SGLangAdapter:
    """Minimal OpenAI-compatible adapter for local SGLang."""

    def __init__(self, base_url: str = DEFAULT_SGLANG_BASE, model: str = DEFAULT_SGLANG_MODEL):
        self.base_url = base_url.rstrip("/")
        self.model = model

    @property
    def _url(self) -> str:
        return f"{self.base_url}/v1/chat/completions"

    def generate(self, messages, response_format=None):
        headers = {"Content-Type": "application/json"}
        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "max_tokens": 2048,
            "temperature": 0.2,
        }
        if response_format:
            payload["response_format"] = response_format
        resp = requests.post(self._url, headers=headers, json=payload, timeout=120)
        resp.raise_for_status()
        data = resp.json()
        return data.get("choices", [{}])[0].get("message", {}).get("content", "{}")


def _check_sglang(base_url: str, timeout: float = 5.0) -> bool:
    try:
        resp = requests.get(f"{base_url.rstrip('/')}/health", timeout=timeout)
        return resp.status_code == 200
    except Exception:
        return False


def run_jian_with_sglang(
    *,
    video_path: Path = Path("demo/data/Jian.mp4"),
    artifacts_root: Path = Path(".artifacts/memorization"),
    run_id: Optional[str] = None,
    attach_frames: int = 4,
    enable_mock_vision: bool = False,
    sglang_base: str = DEFAULT_SGLANG_BASE,
    sglang_model: str = DEFAULT_SGLANG_MODEL,
    skip_sglang_check: bool = False,
) -> Dict[str, Any]:
    """
    Execute the full DAG on the Jian demo video with local SGLang for semantic enhancement.
    Returns a dict with result summary and artifact locations.
    """
    if not video_path.exists():
        raise FileNotFoundError(f"video not found: {video_path}")
    mock_semantic = str(os.getenv("MEMA_SEMANTIC_MOCK", "")).lower() in ("1", "true", "yes")
    if not skip_sglang_check and not mock_semantic and not _check_sglang(sglang_base):
        raise RuntimeError(f"SGLang not reachable at {sglang_base}")

    # Stable run_id for artifact folder
    run_id = run_id or f"jian-sglang-{int(time.time())}"
    routing_ctx: Dict[str, Any] = {
        "tenant_id": "demo-tenant",
        "memory_domain": "demo-domain",
        "run_id": run_id,
        "enable_llm_semantic": True,
        "llm_semantic": {
            "batch": {"mode": "single"},
            "attach_frames": attach_frames,
        },
        # enable diarization/asr/object by default; toggle vision mock via env
        "enable_diarization": True,
        "asr": {"mode": "local"},
        "enable_object": True,
    }

    cfg = OrchestratorConfig(
        concurrency=1,
        max_retries=1,
        cache_dir=str(artifacts_root.parent / ".cache" / "memorization"),
        artifacts_dir=str(artifacts_root),
        step_timeout_ms=0,
        summary_enabled=True,
    )
    orch = Orchestrator(cfg)

    def _wrap(name, fn):
        def _inner(ctx: Dict[str, Any]) -> Dict[str, Any]:
            res = fn(ctx)
            if name == "semantic":
                try:
                    persist_stage_artifact(
                        ctx,
                        "vlm_semantic",
                        {
                            "semantic_llm_debug": ctx.get("semantic_llm_debug"),
                            "semantic_memories": ctx.get("semantic_memories"),
                            "episodic_memories": ctx.get("episodic_memories"),
                            "semantic_objects": ctx.get("semantic_objects"),
                        },
                    )
                except Exception:
                    pass
            return res

        return _inner

    orch.define_dag(
        [
            ("probe", _wrap("probe", step_probe), []),
            ("slice", _wrap("slice", step_slice), ["probe"]),
            ("vision", _wrap("vision", step_vision), ["slice"]),
            ("audio", _wrap("audio", step_audio), ["slice"]),
            ("fusion", _wrap("fusion", step_fusion), ["vision", "audio"]),
            ("build_graph", _wrap("build_graph", step_build_graph), ["fusion"]),
            ("semantic", _wrap("semantic", step_semantic_enhance), ["build_graph"]),
            ("write_memory", _wrap("write_memory", step_write_memory), ["semantic"]),
            ("report", _wrap("report", step_report), ["write_memory"]),
        ]
    )

    llm_provider = None
    if not mock_semantic:
        adapter = SGLangAdapter(base_url=sglang_base, model=sglang_model)
        llm_provider = M3StyleLLMProvider(adapter=adapter)

    extra_ctx = {}
    # Ensure artifact persistence respects caller-provided artifacts_root.
    # observability.persist_stage_artifact reads ctx["orchestrator_config"]["artifacts_dir"].
    extra_ctx["orchestrator_config"] = asdict(cfg)
    if llm_provider is not None:
        extra_ctx["llm_provider"] = llm_provider
    if enable_mock_vision or os.getenv("USE_MOCK_VISION", "0") == "1":
        extra_ctx["detections"] = {
            "face": [
                {"id": "face_det_0", "clip_id": 0, "score": 0.95, "timestamp": 2.0, "model": "mock"},
                {"id": "face_det_1", "clip_id": 0, "score": 0.92, "timestamp": 6.0, "model": "mock"},
            ],
            "object": [
                {"id": "obj_det_0", "clip_id": 0, "label": "laptop", "score": 0.8, "timestamp": 3.0, "model": "mock"},
            ],
        }
        extra_ctx["clusters"] = [
            {"id": "face_0", "type": "PERSON", "evidence_ids": ["face_det_0", "face_det_1"]},
        ]

    res = asyncio.run(orch._run_dag(str(video_path), routing_ctx=routing_ctx, extra_ctx=extra_ctx))

    run_dir = artifacts_root / "graph_builder" / run_id
    graph_path = run_dir / "graph_upsert_request.json"
    vlm_path = run_dir / "vlm_semantic.json"
    artifacts = PipelineArtifacts(graph_path=graph_path, vlm_path=vlm_path if vlm_path.exists() else None, run_dir=run_dir)

    return {
        "ok": res.get("ok", False),
        "run_id": run_id,
        "graph_artifact": str(artifacts.graph_path),
        "vlm_artifact": str(artifacts.vlm_path) if artifacts.vlm_path else None,
        "run_dir": str(artifacts.run_dir),
        "results": res.get("results", {}),
    }


__all__ = ["run_jian_with_sglang", "SGLangAdapter"]
