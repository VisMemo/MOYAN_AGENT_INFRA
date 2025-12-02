"""
benchmark_v1_dataset_ingest.py

Step 1：构造 ~100 条 MemoryEntry + 对应 TKG 节点/边，通过 MemoryService/GraphService
写入真实 Qdrant + Neo4j，用于 v1.0 标定实验的最小数据集。

约束：
- 仅使用已有配置（modules/memory/config/memory.config.yaml）中的 Qdrant/Neo4j 设置；
- 不直接操作底层 store，统一走 MemoryService.write / GraphService.upsert；
- 数据集规模小（100 左右），便于快速验证 pipeline 与依赖。
"""

from __future__ import annotations

import asyncio
import logging
import uuid
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta
from typing import Any, Dict, List

from modules.memory.application.config import load_memory_config
from modules.memory.application.service import MemoryService
from modules.memory.application.graph_service import GraphService
from modules.memory.contracts.memory_models import Edge, MemoryEntry
from modules.memory.contracts.graph_models import (
    Entity as GraphEntity,
    Event as GraphEvent,
    Place as GraphPlace,
    TimeSlice as GraphTimeSlice,
    GraphEdge,
    GraphUpsertRequest,
)
from modules.memory.infra.qdrant_store import QdrantStore
from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.infra.audit_store import AuditStore

# Qdrant 要求 Point ID 必须是 UUID 或无符号整数
# 使用 UUID namespace 确保同一字符串 ID 总是生成相同的 UUID
NAMESPACE_UUID = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@dataclass
class TenantScenario:
    tenant_id: str
    user_id: str
    memory_domain: str


def _build_memory_service_from_config() -> MemoryService:
    cfg = load_memory_config()
    # 避免在受限环境中访问外网：若本地 embedding 模型已准备好，则继续；
    # 否则将 embedding.provider 置为 "none"，仅写入 metadata，不触发远程下载。
    vs_cfg = (cfg.get("memory", {}) or {}).get("vector_store", {}) or {}
    gs_cfg = (cfg.get("memory", {}) or {}).get("graph_store", {}) or {}

    emb_cfg = dict(vs_cfg.get("embedding") or {})
    # 若本地模型路径存在，则保持原配置；否则关闭自动嵌入（只写 Qdrant payload）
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
    # 为 graph touch 配置一个默认 tenant（不会影响写入，仅用于搜索后的 TTL 延寿）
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


def _scenarios() -> List[TenantScenario]:
    return [
        TenantScenario(tenant_id="tenant_home", user_id="user_home", memory_domain="home"),
        TenantScenario(tenant_id="tenant_work", user_id="user_work", memory_domain="work"),
    ]


def _make_entry(
    *,
    entry_id: str,
    kind: str,
    modality: str,
    contents: List[str],
    ts: float,
    clip_id: float,
    tenant: TenantScenario,
    room: str | None = None,
    tags: List[str] | None = None,
) -> MemoryEntry:
    meta: Dict[str, Any] = {
        "timestamp": ts,
        "clip_id": clip_id,
        "user_id": [tenant.user_id],
        "memory_domain": tenant.memory_domain,
        "tenant_id": tenant.tenant_id,
    }
    if room:
        meta["room"] = room
        meta["entities"] = [f"place:{room}"]
    if tags:
        meta["tags"] = list(tags)
    
    # 将字符串 ID 转换为 UUID，确保 Qdrant 兼容
    uuid_id = str(uuid.uuid5(NAMESPACE_UUID, entry_id))
    
    return MemoryEntry(
        id=uuid_id,  # 使用 UUID 格式
        kind=kind,  # 'episodic' | 'semantic'
        modality=modality,  # 'text' / 'image' / ...
        contents=contents,
        metadata=meta,
    )


async def _ingest_small_dataset() -> None:
    svc = _build_memory_service_from_config()
    gsvc = _build_graph_service_from_config()

    now = datetime.now(timezone.utc)
    all_entries: List[MemoryEntry] = []
    all_links: List[Edge] = []

    # 按租户组织图数据
    from collections import defaultdict
    from typing import DefaultDict
    
    tenant_graph_data: DefaultDict[str, Dict[str, List]] = defaultdict(lambda: {
        "entities": [],
        "places": [],
        "events": [],
        "slices": [],
        "edges": [],
    })

    for scenario in _scenarios():
        tenant_id = scenario.tenant_id
        base_clip = 1.0 if scenario.memory_domain == "home" else 100.0
        
        # 5 天，每天 5 个 episodic 事件 → 25 per tenant
        for day_idx in range(5):
            day_start = now - timedelta(days=day_idx)
            day_slice_id = f"{scenario.tenant_id}-day-{day_idx}"
            ts_start = day_start.replace(hour=0, minute=0, second=0, microsecond=0)
            ts_end = ts_start + timedelta(days=1)
            tenant_graph_data[tenant_id]["slices"].append(
                GraphTimeSlice(
                    id=day_slice_id,
                    tenant_id=scenario.tenant_id,
                    kind="day",
                    t_abs_start=ts_start,
                    t_abs_end=ts_end,
                )
            )

            for ev_idx in range(5):
                clip = base_clip + day_idx * 10 + ev_idx
                t = ts_start + timedelta(hours=ev_idx * 3)
                ts_epoch = t.timestamp()
                room = "living_room" if scenario.memory_domain == "home" else "meeting_room"
                tags: List[str] = []
                
                # 根据租户域生成不同的内容，避免交叉污染
                if scenario.memory_domain == "home":
                    if ev_idx == 0:
                        contents = ["早晨在卧室起床，准备新的一天。"]
                        tags = ["INDOOR"]
                        ev_type = "morning_routine"
                    elif ev_idx == 1:
                        contents = ["上午外出买咖啡。"]
                        tags = ["OUTDOOR"]
                        ev_type = "go_out"
                    elif ev_idx == 2:
                        contents = ["下午在客厅看电视放松。"]
                        tags = ["INDOOR", "RELAX"]
                        ev_type = "relax"
                    elif ev_idx == 3:
                        contents = ["傍晚在客厅来回踱步，心情有些焦虑。"]
                        tags = ["ANXIOUS"]
                        ev_type = "anxious"
                    else:
                        contents = ["晚上在沙发上看书放松。"]
                        tags = ["INDOOR", "RELAX"]
                        ev_type = "relax"
                else:  # work domain
                    if ev_idx == 0:
                        contents = ["早晨在办公室打开电脑准备工作。"]
                        tags = ["INDOOR"]
                        ev_type = "morning_routine"
                    elif ev_idx == 1:
                        contents = ["上午外出参加培训。"]
                        tags = ["OUTDOOR"]
                        ev_type = "go_out"
                    elif ev_idx == 2:
                        contents = ["下午在会议室和同事讨论项目。"]
                        tags = ["MEETING"]
                        ev_type = "meeting"
                    elif ev_idx == 3:
                        contents = ["傍晚在办公室加班处理文档。"]
                        tags = ["WORK"]
                        ev_type = "overtime"
                    else:
                        contents = ["晚上在咖啡厅整理工作笔记。"]
                        tags = ["WORK", "OUTDOOR"]
                        ev_type = "work_note"

                mid = f"{scenario.tenant_id}-mem-{day_idx}-{ev_idx}"
                entry = _make_entry(
                    entry_id=mid,
                    kind="episodic",
                    modality="text",
                    contents=contents,
                    ts=ts_epoch,
                    clip_id=clip,
                    tenant=scenario,
                    room=room,
                    tags=tags,
                )
                all_entries.append(entry)

                # 图节点：Event + Place + Entity(Me)
                ent_id = f"{scenario.tenant_id}-me"
                if not any(e.id == ent_id for e in tenant_graph_data[tenant_id]["entities"]):
                    tenant_graph_data[tenant_id]["entities"].append(
                        GraphEntity(
                            id=ent_id,
                            tenant_id=scenario.tenant_id,
                            type="PERSON",
                            manual_name="Me",
                        )
                    )
                place_id = f"{scenario.tenant_id}-place-{room}"
                if not any(p.id == place_id for p in tenant_graph_data[tenant_id]["places"]):
                    tenant_graph_data[tenant_id]["places"].append(
                        GraphPlace(
                            id=place_id,
                            tenant_id=scenario.tenant_id,
                            name=room,
                            area_type="indoor" if room.endswith("room") else "outdoor",
                        )
                    )
                ev_id = f"{scenario.tenant_id}-event-{day_idx}-{ev_idx}"
                tenant_graph_data[tenant_id]["events"].append(
                    GraphEvent(
                        id=ev_id,
                        tenant_id=scenario.tenant_id,
                        summary=contents[0],
                        t_abs_start=t,
                        t_abs_end=t + timedelta(minutes=5),
                        source="benchmark_v1",
                        tags=tags,
                        type=ev_type,
                    )
                )
                # 关系：INVOLVES / OCCURS_AT / COVERS_EVENT
                tenant_graph_data[tenant_id]["edges"].append(
                    GraphEdge(
                        src_id=ev_id,
                        dst_id=ent_id,
                        tenant_id=scenario.tenant_id,
                        rel_type="INVOLVES",
                        src_type="Event",
                        dst_type="Entity",
                    )
                )
                tenant_graph_data[tenant_id]["edges"].append(
                    GraphEdge(
                        src_id=ev_id,
                        dst_id=place_id,
                        tenant_id=scenario.tenant_id,
                        rel_type="OCCURS_AT",
                        src_type="Event",
                        dst_type="Place",
                    )
                )
                tenant_graph_data[tenant_id]["edges"].append(
                    GraphEdge(
                        src_id=day_slice_id,
                        dst_id=ev_id,
                        tenant_id=scenario.tenant_id,
                        rel_type="COVERS_EVENT",
                        src_type="TimeSlice",
                        dst_type="Event",
                    )
                )

    logger.info("Writing %d memory entries via MemoryService...", len(all_entries))
    await svc.write(all_entries, links=all_links)

    # 按租户逐个写入图数据
    for tenant_id, data in tenant_graph_data.items():
        logger.info(
            "Upserting graph for tenant %s: %d entities, %d places, %d events, %d timeslices, %d edges",
            tenant_id,
            len(data["entities"]),
            len(data["places"]),
            len(data["events"]),
            len(data["slices"]),
            len(data["edges"]),
        )
        await gsvc.upsert(
            GraphUpsertRequest(
                segments=[],
                evidences=[],
                utterances=[],
                entities=data["entities"],
                events=data["events"],
                places=data["places"],
                time_slices=data["slices"],
                regions=[],
                states=[],
                knowledge=[],
                pending_equivs=[],
                edges=data["edges"],
            )
        )
    
    logger.info("benchmark_v1 ingest completed (small dataset).")


async def main() -> None:
    # 确保 Qdrant 集合存在
    svc = _build_memory_service_from_config()
    logger.info("Ensuring Qdrant collections...")
    await svc.vectors.ensure_collections()
    logger.info("Collections ready")
    
    await _ingest_small_dataset()


if __name__ == "__main__":
    asyncio.run(main())
