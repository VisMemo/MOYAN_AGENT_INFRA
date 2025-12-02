"""
benchmark_v1_l4_l5_queries.py

Step 3：在真实 Neo4j 环境下跑通 L4/L5 验收场景（情绪/对话/排他性/无出门日），
作为 v1.0 发布前的高阶检索对标。脚本聚合并复用已有的场景化小图测试：

  - 聚会对话（存在/否定）                → test_neo4j_retrieval_l4_l5_basic.py::test_party_talk_to_scenario
  - “完全没出门”的日期（否定逻辑）       → test_neo4j_retrieval_l4_l5_basic.py::test_days_without_outdoor
  - 焦虑情绪下的行为（情绪+行为联合）    → test_neo4j_retrieval_l4_l5_patterns.py::test_anxious_behavior_scenario
  - 只有我和女友两人的场景（排他性）     → test_neo4j_retrieval_l4_l5_patterns.py::test_only_two_person_scenes

运行方式（需本地 Neo4j 已启动，凭据从 memory.config.yaml 读取）：

  NO_PROXY=localhost,127.0.0.1 HTTP_PROXY= HTTPS_PROXY= ALL_PROXY= all_proxy= http_proxy= https_proxy= \\
    uv run python scripts/benchmark_v1_l4_l5_queries.py

注意：
- 每个场景内部会清空数据库（DETACH DELETE），请勿在生产库执行。
- 仅依赖 Neo4j，不触碰 Qdrant 或 Embedding 模型。
"""

from __future__ import annotations

import asyncio
import logging
import os
import sys
from pathlib import Path
from typing import Callable, Awaitable

# 添加项目根目录和scripts目录到 Python 路径
PROJECT_ROOT = Path(__file__).parent.parent
SCRIPTS_DIR = Path(__file__).parent
sys.path.insert(0, str(PROJECT_ROOT))
sys.path.insert(0, str(SCRIPTS_DIR))

from modules.memory.application.config import load_memory_config
from modules.memory.infra.neo4j_store import Neo4jStore

# 导入 scripts 下的测试场景函数
from test_neo4j_retrieval_l4_l5_basic import (
    test_party_talk_to_scenario,
    test_days_without_outdoor,
)
from test_neo4j_retrieval_l4_l5_patterns import (
    test_anxious_behavior_scenario,
    test_only_two_person_scenes,
)

# 强制关闭代理，确保本地直连 Neo4j
os.environ.pop("HTTP_PROXY", None)
os.environ.pop("HTTPS_PROXY", None)
os.environ.pop("ALL_PROXY", None)
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)
os.environ.pop("all_proxy", None)
os.environ["NO_PROXY"] = "*"


logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s", force=True)
logger = logging.getLogger(__name__)


def _build_store_from_config() -> Neo4jStore:
    cfg = load_memory_config()
    gs_cfg = (cfg.get("memory", {}) or {}).get("graph_store", {}) or {}
    settings = {
        "uri": gs_cfg.get("uri", "bolt://localhost:7687"),
        "user": gs_cfg.get("user", "neo4j"),
        "password": gs_cfg.get("password"),
        "database": gs_cfg.get("database", "neo4j"),
    }
    store = Neo4jStore(settings)
    if not store._driver:
        raise SystemExit("Failed to initialize Neo4j driver – check uri/user/password")
    return store


async def _run_scenarios(store: Neo4jStore, db: str) -> None:
    """串行运行 4 个 L4/L5 场景，每个场景内部会清库 + 构图 + 断言。"""
    scenarios: list[tuple[str, Callable[[Neo4jStore, str], Awaitable[None]]]] = [
        ("party_talk_to", test_party_talk_to_scenario),
        ("days_without_outdoor", test_days_without_outdoor),
        ("anxious_behavior", test_anxious_behavior_scenario),
        ("only_two_person_scenes", test_only_two_person_scenes),
    ]
    for name, fn in scenarios:
        logger.info("== Running scenario: %s ==", name)
        await fn(store, db)
        logger.info("✓ Scenario %s PASSED", name)


async def main() -> None:
    store = _build_store_from_config()
    db = (load_memory_config().get("memory", {}) or {}).get("graph_store", {}).get("database", "neo4j")
    await _run_scenarios(store, db)
    logger.info("ALL TESTS PASSED (benchmark_v1_l4_l5_queries)")


if __name__ == "__main__":
    asyncio.run(main())
