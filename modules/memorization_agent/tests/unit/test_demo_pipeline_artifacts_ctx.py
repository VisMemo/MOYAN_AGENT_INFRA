from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any, Dict, Optional

import pytest

from modules.memorization_agent.application import demo_pipeline
from modules.memorization_agent.application.orchestrator import Orchestrator


@pytest.mark.unit
def test_demo_pipeline_injects_orchestrator_config(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    artifacts_root = tmp_path / ".artifacts_sglang_test"

    async def _fake_run_dag(
        self: Orchestrator,
        video_path: str,
        *,
        routing_ctx: Optional[Dict[str, Any]] = None,
        extra_ctx: Optional[Dict[str, Any]] = None,
    ) -> Dict[str, Any]:
        assert isinstance(extra_ctx, dict)
        assert "orchestrator_config" in extra_ctx
        cfg = extra_ctx["orchestrator_config"]
        assert isinstance(cfg, dict)
        assert cfg.get("artifacts_dir") == str(artifacts_root)
        return {"ok": True, "results": {}}

    monkeypatch.setattr(Orchestrator, "_run_dag", _fake_run_dag, raising=True)
    monkeypatch.setenv("MEMA_SEMANTIC_MOCK", "1")

    video = tmp_path / "Jian.mp4"
    video.write_bytes(b"x")

    out = demo_pipeline.run_jian_with_sglang(
        video_path=video,
        artifacts_root=artifacts_root,
        run_id="jian-sglang-test",
        skip_sglang_check=True,
        enable_mock_vision=True,
    )
    assert out["run_dir"].startswith(str(artifacts_root))

