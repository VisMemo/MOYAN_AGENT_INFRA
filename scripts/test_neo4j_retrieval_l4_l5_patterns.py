"""
Neo4j 小图检索对标（v0.9 第二批）：

场景 C（L4 语义 + 情绪）：我看起来很焦虑的时候都在做什么？
  - Event 带 emotion 标签（ANXIOUS / CALM），通过 Cypher 找出 ANXIOUS 事件的行为摘要。

场景 D（L5 排他性）：查找只有我和我女朋友两个人的场景（没有第三人）。
  - Event 通过 INVOLVES 链接多个 Entity，基于参与者集合判断“恰好两人且集合=={me, gf}”。
"""

import asyncio
import logging
from datetime import datetime, timezone, timedelta

from modules.memory.infra.neo4j_store import Neo4jStore

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def _clear_db(store: Neo4jStore, database: str) -> None:
    if not store._driver:
        raise RuntimeError("Neo4j driver not initialized")
    with store._driver.session(database=database) as sess:  # type: ignore[attr-defined]
        sess.run("MATCH (n) DETACH DELETE n")


async def test_anxious_behavior_scenario(store: Neo4jStore, database: str) -> None:
    """L4：情绪 + 行为联合——“我看起来很焦虑的时候都在做什么？”"""
    tenant = "test_tenant_l4_anxious"
    await _clear_db(store, database)

    now = datetime.now(timezone.utc)
    cypher = """
    CREATE (me:Entity {tenant_id:$tenant, id:'me', type:'PERSON', manual_name:'Me'}),
           (e_anx:Event {
             tenant_id:$tenant,
             id:'ev-anxious',
             summary:'Pacing nervously and smoking',
             emotion:'ANXIOUS',
             t_abs_start:$t1,
             t_abs_end:$t1e,
             source:'test'
           }),
           (e_calm:Event {
             tenant_id:$tenant,
             id:'ev-calm',
             summary:'Reading a book on the sofa',
             emotion:'CALM',
             t_abs_start:$t2,
             t_abs_end:$t2e,
             source:'test'
           }),
           (e_anx)-[:INVOLVES]->(me),
           (e_calm)-[:INVOLVES]->(me)
    """
    params = {
        "tenant": tenant,
        "t1": now.isoformat(),
        "t1e": (now + timedelta(minutes=5)).isoformat(),
        "t2": (now + timedelta(hours=1)).isoformat(),
        "t2e": (now + timedelta(hours=1, minutes=5)).isoformat(),
    }
    with store._driver.session(database=database) as sess:  # type: ignore[attr-defined]
        sess.run(cypher, params)

        # 查询：所有 emotion='ANXIOUS' 的事件及其摘要
        q = """
        MATCH (e:Event {tenant_id:$tenant})
        WHERE e.emotion = 'ANXIOUS'
        RETURN collect({id:e.id, summary:e.summary}) AS anxious_events
        """
        r = sess.run(q, tenant=tenant).single()
        anxious_events = r["anxious_events"] if r is not None else []
        ids = {e["id"] for e in anxious_events}
        summaries = {e["summary"] for e in anxious_events}

        assert "ev-anxious" in ids, f"expected ev-anxious, got {ids}"
        assert all("Pacing" in s or "smoking" in s or "Pacing nervously" in s for s in summaries), summaries

    logger.info("L4 anxious behavior scenario: PASSED")


async def test_only_two_person_scenes(store: Neo4jStore, database: str) -> None:
    """L5：排他性——只包含我和女友两人的场景。"""
    tenant = "test_tenant_l5_only_two"
    await _clear_db(store, database)

    cypher = """
    CREATE (me:Entity {tenant_id:$tenant, id:'me', type:'PERSON', manual_name:'Me'}),
           (gf:Entity {tenant_id:$tenant, id:'gf', type:'PERSON', manual_name:'Girlfriend'}),
           (other:Entity {tenant_id:$tenant, id:'other', type:'PERSON', manual_name:'Other'}),
           // scene-2: 只有 me 和 gf
           (s2:Event {tenant_id:$tenant, id:'scene-2', summary:'Dinner with girlfriend'}),
           (s2)-[:INVOLVES]->(me),
           (s2)-[:INVOLVES]->(gf),
           // scene-3: me, gf 和第三人
           (s3:Event {tenant_id:$tenant, id:'scene-3', summary:'Party with friends'}),
           (s3)-[:INVOLVES]->(me),
           (s3)-[:INVOLVES]->(gf),
           (s3)-[:INVOLVES]->(other)
    """
    with store._driver.session(database=database) as sess:  # type: ignore[attr-defined]
        sess.run(cypher, {"tenant": tenant})

        q = """
        MATCH (e:Event {tenant_id:$tenant})-[:INVOLVES]->(p:Entity {tenant_id:$tenant})
        WITH e, collect(DISTINCT p.id) AS participants
        WHERE size(participants) = 2
          AND all(x IN participants WHERE x IN [$me_id, $gf_id])
        RETURN collect(e.id) AS two_only
        """
        r = sess.run(q, tenant=tenant, me_id="me", gf_id="gf").single()
        two_only = set(r["two_only"] or []) if r is not None else set()
        assert "scene-2" in two_only, f"expected scene-2 as two-only scene, got {two_only}"
        assert "scene-3" not in two_only, "scene-3 has a third person and must not be returned"

    logger.info("L5 only-two-person scenes scenario: PASSED")


async def main() -> None:
    settings = {
        "uri": "bolt://localhost:7687",
        "user": "neo4j",
        "password": "zhaoxiang973100",
        "database": "neo4j",
    }
    store = Neo4jStore(settings)
    if not store._driver:
        raise SystemExit("Failed to initialize Neo4j driver")

    db = settings["database"]
    await test_anxious_behavior_scenario(store, db)
    await test_only_two_person_scenes(store, db)
    logger.info("ALL TESTS PASSED (L4/L5 patterns)")


if __name__ == "__main__":
    asyncio.run(main())

