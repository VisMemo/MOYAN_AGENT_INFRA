from pathlib import Path

from control_agent.config.manager import load_config_from_source


def test_hydra_loader_overrides(monkeypatch):
    monkeypatch.setenv("CONTROL_MEMORY_URL", "http://mem.local")
    cfg = load_config_from_source(use_hydra=True, overrides=["execution.max_parallel_per_layer=2"])
    assert cfg.execution.get("max_parallel_per_layer") == 2
    # ensure env expansion works through Hydra
    assert cfg.memory.get("service_url") == "http://mem.local"


def test_hydra_loader_fallback_yaml(tmp_path: Path):
    cfg_file = tmp_path / "control_agent.yaml"
    cfg_file.write_text(
        """
        tail:
          tool_tail_history_n: 6
        execution:
          max_parallel_per_layer: 5
        """,
        encoding="utf-8",
    )
    cfg = load_config_from_source(path=cfg_file, use_hydra=False)
    assert cfg.tail.get("tool_tail_history_n") == 6
    assert cfg.execution.get("max_parallel_per_layer") == 5
