from __future__ import annotations

import os
import sys
from pathlib import Path


def test_process_uses_repo_venv_interpreter():
    """确保测试使用仓库下 .venv 的解释器运行（用户要求）。"""
    # venv 的 sys.executable 可能指向系统解释器，但 sys.prefix 应指向 .venv 目录
    prefix = Path(sys.prefix).resolve()
    repo_venv = (Path.cwd() / ".venv").resolve()
    assert str(repo_venv) in str(prefix), f"Prefix {prefix} is not under {repo_venv}"
