from __future__ import annotations

import os
import sys
from pathlib import Path

from demo.backend.services.nb02_runner import setup_env_from_nb02


def test_setup_env_from_nb02_injects_project_root_and_llm_debug():
    # 记录调用前 sys.path
    before = set(map(str, sys.path))
    setup_env_from_nb02()
    after = set(map(str, sys.path))
    # 断言：项目根（包含 modules/ 的目录）已注入到 sys.path
    project_root = Path.cwd()
    while project_root.parent != project_root and not (project_root / "modules").exists():
        project_root = project_root.parent
    assert str(project_root) in after or str(project_root) in before
    # 断言：LLM 调试环境变量已设置
    assert os.environ.get("LLM_DEBUG") == "1"
    assert os.environ.get("LLM_BASE_URL") is not None

