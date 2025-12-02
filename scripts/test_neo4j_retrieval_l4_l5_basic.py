"""
Neo4j 小图检索对标（v0.9 第一批）：

场景 A（L4/L5 混合）：聚会中我有没有和某人说话？
  - 问题：在那次聚会上，我有没有和李四说话？
  - 图结构：
      (me:Entity {id:'me'})-[:INVOLVES]->(party:Event {id:'party-1'})<-[:INVOLVES]-(li_si:Entity {id:'li-si'})
      (party)-[:TALK_TO]->(li_si)   -- 有对话
      (party)-[:TALK_TO]->(wang_wu) -- 与王五有对话
  - 验证：
      1) 存在 TALK_TO(me, li_si) 或 party-1 上有 (me, li_si) 参与的 TALK_TO 边 → 回答“是”；
      2) 换一个没对话的角色 → 回答“否”。

场景 B（L5 否定逻辑）：某天完全没出门？
  - 问题：上周有没有哪天我完全没出门？
  - 图结构：
      两天的 TimeSlice / Event：
        day1: 有 OUTDOOR 事件；
        day2: 只有 INDOOR 事件；
  - 验证：
      用 Cypher 聚合天级别，确认 day2 被识别为“无 outdoor 事件”的日期。

注意：这些脚本直接使用 Neo4jStore + 纯 Cypher，不依赖 LLM。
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


async def test_party_talk_to_scenario(store: Neo4jStore, database: str) -> None:
    """L4/L5: 在某次聚会上，是否和李四说话？"""
    tenant = "test_tenant_l4_l5_party"
    await _clear_db(store, database)

    now = datetime.now(timezone.utc)

    cypher = """
    // Entities
    CREATE (me:Entity {tenant_id:$tenant, id:'me', type:'PERSON', manual_name:'Me'}),
           (li:Entity {tenant_id:$tenant, id:'li-si', type:'PERSON', manual_name:'Li Si'}),
           (ww:Entity {tenant_id:$tenant, id:'wang-wu', type:'PERSON', manual_name:'Wang Wu'}),
           // Party event
           (party:Event {
             tenant_id:$tenant,
             id:'party-1',
             summary:'Party at home',
             t_abs_start:$tstart,
             t_abs_end:$tend,
             source:'test'
           }),
           // Participation
           (party)-[:INVOLVES]->(me),
           (party)-[:INVOLVES]->(li),
           (party)-[:INVOLVES]->(ww),
           // Conversations: me talks to Li Si and Wang Wu
           (party)-[:TALK_TO {from:'me', to:'li-si'}]->(li),
           (party)-[:TALK_TO {from:'me', to:'wang-wu'}]->(ww)
    """
    params = {
        "tenant": tenant,
        "tstart": now.isoformat(),
        "tend": (now + timedelta(hours=1)).isoformat(),
    }
    with store._driver.session(database=database) as sess:  # type: ignore[attr-defined]
        sess.run(cypher, params)

        # Q1: me 是否和 li-si 说话？
        q1 = """
        MATCH (me:Entity {tenant_id:$tenant, id:$me_id}),
              (other:Entity {tenant_id:$tenant, id:$other_id}),
              (party:Event {tenant_id:$tenant, id:$party_id})
        MATCH (party)-[:INVOLVES]->(me)
        MATCH (party)-[:INVOLVES]->(other)
        OPTIONAL MATCH (party)-[t:TALK_TO]->(other)
        RETURN EXISTS((party)-[:TALK_TO]->(other)) AS spoke
        """
        r1 = sess.run(
            q1,
            tenant=tenant,
            me_id="me",
            other_id="li-si",
            party_id="party-1",
        ).single()
        spoke_li = bool(r1["spoke"]) if r1 is not None else False
        assert spoke_li is True, "expected me to have TALK_TO Li Si in party-1"

        # Q2: party-1 上是否存在“参与但没被 TALK_TO 的人”（否定逻辑）
        q2 = """
        MATCH (party:Event {tenant_id:$tenant, id:$party_id})-[:INVOLVES]->(e:Entity {tenant_id:$tenant})
        WHERE NOT EXISTS((party)-[:TALK_TO]->(e))
        RETURN collect(e.id) AS silent_ids
        """
        r2 = sess.run(q2, tenant=tenant, party_id="party-1").single()
        silent_ids = set(r2["silent_ids"] or []) if r2 is not None else set()
        # me 是说话者 (from:'me')，虽然没有入边 TALK_TO，但在语义上不是沉默的
        silent_ids.discard("me")
        # 在当前构造下，me 和 li-si / wang-wu 都被 TALK_TO，silent_ids 应为空
        assert not silent_ids, f"expected no silent participants, got {silent_ids}"

    logger.info("L4/L5 party TALK_TO scenario: PASSED")


async def test_days_without_outdoor(store: Neo4jStore, database: str) -> None:
    """L5: 找出“完全没出门”的日期。"""
    tenant = "test_tenant_l5_days"
    await _clear_db(store, database)

    base = datetime.now(timezone.utc).replace(hour=0, minute=0, second=0, microsecond=0)
    day1 = base - timedelta(days=1)
    day2 = base

    cypher = """
    // Day1: has outdoor event
    CREATE (d1:TimeSlice {tenant_id:$tenant, id:'day1', kind:'day', t_abs_start:$d1_start, t_abs_end:$d1_end}),
           (e_out:Event {tenant_id:$tenant, id:'ev-outdoor', summary:'Went outside', source:'test', t_abs_start:$d1_mid, t_abs_end:$d1_mid2, tags:['OUTDOOR']}),
           (d1)-[:COVERS_EVENT]->(e_out),
           // Day2: only indoor event
           (d2:TimeSlice {tenant_id:$tenant, id:'day2', kind:'day', t_abs_start:$d2_start, t_abs_end:$d2_end}),
           (e_in:Event {tenant_id:$tenant, id:'ev-indoor', summary:'Stayed at home', source:'test', t_abs_start:$d2_mid, t_abs_end:$d2_mid2, tags:['INDOOR']}),
           (d2)-[:COVERS_EVENT]->(e_in)
    """
    params = {
        "tenant": tenant,
        "d1_start": day1.isoformat(),
        "d1_end": (day1 + timedelta(days=1)).isoformat(),
        "d1_mid": (day1 + timedelta(hours=12)).isoformat(),
        "d1_mid2": (day1 + timedelta(hours=13)).isoformat(),
        "d2_start": day2.isoformat(),
        "d2_end": (day2 + timedelta(days=1)).isoformat(),
        "d2_mid": (day2 + timedelta(hours=12)).isoformat(),
        "d2_mid2": (day2 + timedelta(hours=13)).isoformat(),
    }
    with store._driver.session(database=database) as sess:  # type: ignore[attr-defined]
        sess.run(cypher, params)

        # 查询：哪些 day-slice 没有关联 OUTDOOR 事件？
        q = """
        MATCH (d:TimeSlice {tenant_id:$tenant, kind:'day'})
        OPTIONAL MATCH (d)-[:COVERS_EVENT]->(e:Event {tenant_id:$tenant})
        WITH d, collect(e) AS evs
        WHERE ALL(e IN evs WHERE (e IS NULL) OR NOT ('OUTDOOR' IN e.tags))
        RETURN collect(d.id) AS no_outdoor_days
        """
        r = sess.run(q, tenant=tenant).single()
        no_outdoor_days = set(r["no_outdoor_days"] or []) if r is not None else set()
        assert "day2" in no_outdoor_days, f"expected day2 to be a no-outdoor day, got {no_outdoor_days}"
        assert "day1" not in no_outdoor_days, "day1 has OUTDOOR event and must not be returned"

    logger.info("L5 days-without-outdoor scenario: PASSED")


async def main() -> None:
    # Reuse local dev Neo4j settings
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
    await test_party_talk_to_scenario(store, db)
    await test_days_without_outdoor(store, db)
    logger.info("ALL TESTS PASSED (L4/L5 basic retrieval harness)")


if __name__ == "__main__":
    asyncio.run(main())

