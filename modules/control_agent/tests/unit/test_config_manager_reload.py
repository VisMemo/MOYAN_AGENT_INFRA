from __future__ import annotations

from pathlib import Path


def test_config_manager_reload_good_bad(tmp_path: Path) -> None:
    from control_agent.config.manager import ConfigManager

    cfg_path = tmp_path / "control_agent.yaml"
    cfg_path.write_text(
        """
tail:
  simple_tail_history_n: 2
""",
        encoding="utf-8",
    )

    cm = ConfigManager()
    cm.load_from_path(cfg_path)
    assert cm.current.tail.get("simple_tail_history_n") == 2

    # update to new value and reload
    cfg_path.write_text(
        """
tail:
  simple_tail_history_n: 6
""",
        encoding="utf-8",
    )
    assert cm.reload() is True
    assert cm.current.tail.get("simple_tail_history_n") == 6

    # write bad YAML and ensure reload returns False and value unchanged
    cfg_path.write_text("::bad_yaml::", encoding="utf-8")
    assert cm.reload() is False
    assert cm.current.tail.get("simple_tail_history_n") == 6

