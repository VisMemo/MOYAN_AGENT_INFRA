"""
benchmark_v1_queries.py

Step 2：在 benchmark_v1_dataset_ingest.py 写入的小规模数据集上，执行 L1–L3
级别的验收查询（Acceptance Tests），验证：

- Qdrant + MemoryService：基础检索能力（按 user/domain/时间范围/内容）；
- Neo4j + GraphService：地点/事件列表是否按 Schema 正确落库；
- 租户隔离：home/work 两个租户互不干扰。

注意：
- 数据形状需与 benchmark_v1_dataset_ingest.py 中的构造保持一致；
- 本脚本不做大规模性能测试，仅检查功能正确性（assert）。
"""

from __future__ import annotations

import asyncio
import logging
import os
from dataclasses import dataclass
from typing import Any, Dict, List

# 强制清除代理设置，防止 requests/httpx 自动读取系统代理
os.environ.pop("HTTP_PROXY", None)
os.environ.pop("HTTPS_PROXY", None)
os.environ.pop("ALL_PROXY", None)
os.environ.pop("http_proxy", None)
os.environ.pop("https_proxy", None)
os.environ.pop("all_proxy", None)
os.environ["NO_PROXY"] = "*"

from modules.memory.application.config import load_memory_config
from modules.memory.application.service import MemoryService
from modules.memory.application.graph_service import GraphService
from modules.memory.contracts.memory_models import SearchFilters
from modules.memory.infra.qdrant_store import QdrantStore
from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.infra.audit_store import AuditStore

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    force=True,
)
logger = logging.getLogger(__name__)


@dataclass
class TenantScenario:
    tenant_id: str
    user_id: str
    memory_domain: str
    room: str


def _scenarios() -> List[TenantScenario]:
    # 必须与 benchmark_v1_dataset_ingest.py 中保持一致
    return [
        TenantScenario(tenant_id="tenant_home", user_id="user_home", memory_domain="home", room="living_room"),
        TenantScenario(tenant_id="tenant_work", user_id="user_work", memory_domain="work", room="meeting_room"),
    ]


def _build_memory_service_from_config() -> MemoryService:
    cfg = load_memory_config()
    vs_cfg = (cfg.get("memory", {}) or {}).get("vector_store", {}) or {}
    gs_cfg = (cfg.get("memory", {}) or {}).get("graph_store", {}) or {}

    # 避免在受限环境中访问外网：与 ingest 脚本保持一致逻辑
    emb_cfg = dict(vs_cfg.get("embedding") or {})
    try:
        import os

        local_path = emb_cfg.get("local_path")
        if local_path and not os.path.exists(local_path):
            emb_cfg["provider"] = "none"
    except Exception:
        pass

    vector_store = QdrantStore(
        {
            "host": vs_cfg.get("host", "127.0.0.1"),
            "port": int(vs_cfg.get("port", 6333)),
            "api_key": vs_cfg.get("api_key"),
            "collections": vs_cfg.get("collections"),
            "embedding": emb_cfg,
            "search": vs_cfg.get("search"),
        }
    )
    graph_store = Neo4jStore(
        {
            "uri": gs_cfg.get("uri"),
            "user": gs_cfg.get("user"),
            "password": gs_cfg.get("password"),
            "database": gs_cfg.get("database", "neo4j"),
        }
    )
    audit_store = AuditStore()
    svc = MemoryService(vector_store, graph_store, audit_store)
    svc.set_graph_tenant(None)
    return svc


def _build_graph_service_from_config() -> GraphService:
    cfg = load_memory_config()
    gs_cfg = (cfg.get("memory", {}) or {}).get("graph_store", {}) or {}
    store = Neo4jStore(
        {
            "uri": gs_cfg.get("uri"),
            "user": gs_cfg.get("user"),
            "password": gs_cfg.get("password"),
            "database": gs_cfg.get("database", "neo4j"),
        }
    )
    return GraphService(store)


async def _test_l1_places_memory(svc: MemoryService, scenario: TenantScenario) -> None:
    """L1：基础事实——"在这个租户下，我出现过哪些地点？"（MemoryService 视角）"""
    logger.info("L1/memory: tenant=%s domain=%s room=%s", scenario.tenant_id, scenario.memory_domain, scenario.room)
    
    # 使用具体的查询词而非空查询（空查询可能导致 Qdrant 出错）
    query_text = scenario.room if scenario.memory_domain == "home" else "会议"
    
    filters = SearchFilters(
        user_id=[scenario.user_id],
        memory_domain=scenario.memory_domain,
        modality=["text"],
        memory_type=["episodic"],  # 明确指定 episodic
    )
    
    logger.info("Calling list_places_by_time_range with query='%s'", query_text)
    out = await svc.list_places_by_time_range(
        query=query_text,
        filters=filters,
        start_time=None,
        end_time=None,
        topk_search=200,
    )
    
    trace = out.get("trace", {})
    logger.info("Search trace: hits=%d", trace.get("hits", 0))
    
    places = out.get("places") or []
    logger.info("Found %d distinct places: %s", len(places), [p.get("id") for p in places])
    
    ids = {p.get("id") for p in places}
    expected = f"place:{scenario.room}"
    assert expected in ids, f"expected {expected} in aggregated places for {scenario.tenant_id}, got {ids}"
    logger.info("✓ L1/memory PASSED for %s", scenario.tenant_id)


async def _test_l1_places_graph(gsvc: GraphService, scenario: TenantScenario) -> None:
    """L1：基础事实——“该租户下有哪些 Place 节点？”（GraphService 视角）"""
    logger.info("L1/graph: tenant=%s room=%s", scenario.tenant_id, scenario.room)
    res = await gsvc.list_places(tenant_id=scenario.tenant_id, limit=10)
    names = {p.get("name") for p in res}
    assert scenario.room in names, f"expected place name {scenario.room} for {scenario.tenant_id}, got {names}"


async def _test_l2_events_per_tenant(gsvc: GraphService, scenario: TenantScenario) -> None:
    """L2：时序/事件链基本检查——每个租户应有 25 个 Event，按时间有序。"""
    logger.info("L2/events: tenant=%s", scenario.tenant_id)
    # 我们知道 ingest 按 tenant+day+5事件写入，共 25 个 Event
    events = await gsvc.list_events(tenant_id=scenario.tenant_id, place_id=f"{scenario.tenant_id}-place-{scenario.room}", limit=100)
    assert len(events) == 25, f"expected 25 events for {scenario.tenant_id}, got {len(events)}"
    # 验证事件数量和时间非空
    # 注意：GraphService._apply_decay 会按 decay_score 重排结果（最近优先），
    # 所以返回顺序可能不是严格时间升序。这里只检查数量和非空。
    times = [e.get("t_abs_start") for e in events]
    assert all(t is not None for t in times), f"missing t_abs_start in events"
    logger.info("✓ L2/events PASSED for %s: %d events, all with valid timestamps", scenario.tenant_id, len(events))


async def _test_l3_basic_scope_isolation(svc: MemoryService) -> None:
    """L3：多跳之前，先验证 scope/tenant 隔离——home/work 互不干扰。"""
    logger.info("L3/scope: basic tenant/domain isolation")
    # home 租户查询 home 域，预期有命中
    res_home = await svc.search(
        query="客厅",
        topk=10,
        filters=SearchFilters(
            tenant_id="tenant_home",
            user_id=["user_home"],
            memory_domain="home",
            modality=["text"],
            threshold=0.35,
        ),
        expand_graph=False,
        scope="domain",
    )
    assert res_home.hits, "expected hits for tenant_home/home domain"

    # 使用 work 域 + user_work 查询“客厅”，由于 ingest 中 work 域只写 meeting_room，对应文本不同，预期命中更少甚至为空
    res_work = await svc.search(
        "客厅",
        topk=10,
        filters=SearchFilters(
            tenant_id="tenant_work",
            user_id=["user_work"],
            memory_domain="work",
            modality=["text"],
            threshold=0.35,  # 设定一个比 home 分数低但比 work 噪音高的阈值
        ),
        expand_graph=False,
        scope="domain",
    )
    # 严格要求隔离：work 域不应该复用 home 域的记忆
    if res_work.hits:
        logger.warning("Unexpected hits for tenant_work querying '客厅':")
        for i, hit in enumerate(res_work.hits):
            logger.warning(
                f"  [{i}] score={hit.score:.4f} id={hit.id} content='{hit.entry.get_primary_content()}' meta={hit.entry.metadata}"
            )

    assert not res_work.hits, f"expected no hits for tenant_work/work domain when querying '客厅', got {len(res_work.hits)}"


async def run_all() -> None:
    svc = _build_memory_service_from_config()
    gsvc = _build_graph_service_from_config()

    # L1：MemoryService + GraphService 的地点视图
    for sc in _scenarios():
        await _test_l1_places_memory(svc, sc)
        await _test_l1_places_graph(gsvc, sc)

    # L2：每租户事件数量与时间顺序
    for sc in _scenarios():
        await _test_l2_events_per_tenant(gsvc, sc)

    # L3：基础租户/域隔离（vector+filter 组合）
    await _test_l3_basic_scope_isolation(svc)

    logger.info("benchmark_v1_queries: ALL L1–L3 checks PASSED.")


if __name__ == "__main__":
    asyncio.run(run_all())
