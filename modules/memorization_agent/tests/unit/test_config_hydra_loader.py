import os
from pathlib import Path

from modules.memorization_agent.application.config import load_memorization_config


def test_hydra_loader_env_and_overrides(monkeypatch):
    monkeypatch.setenv("MEMA_MEMORY_BASE_URL", "http://mem.local")
    cfg = load_memorization_config(
        use_hydra=True,
        overrides=["pipeline.concurrency=3"],
    )
    assert cfg["memory"]["base_url"] == "http://mem.local"
    assert cfg["pipeline"]["concurrency"] == 3


def test_hydra_loader_custom_path(monkeypatch, tmp_path: Path):
    content = """
    pipeline:
      concurrency: 1
    memory:
      base_url: http://x
    """
    cfg_file = tmp_path / "memorization.config.yaml"
    cfg_file.write_text(content, encoding="utf-8")
    cfg = load_memorization_config(path=str(cfg_file), use_hydra=False)
    assert cfg["pipeline"]["concurrency"] == 1
    assert cfg["memory"]["base_url"] == "http://x"


def test_hydra_disable(monkeypatch):
    monkeypatch.delenv("USE_HYDRA_CONFIG", raising=False)
    cfg = load_memorization_config(use_hydra=False)
    assert cfg["pipeline"]  # basic defaults still present
    assert cfg["memory"]
