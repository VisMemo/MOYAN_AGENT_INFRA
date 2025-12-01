import asyncio
import logging
import os
import sys

from modules.memory.contracts.graph_models import PendingEquiv, Entity
from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.infra.equiv_store import EquivStore

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _settings():
    return {
        "uri": os.environ.get("NEO4J_URI", "bolt://127.0.0.1:7687"),
        "user": os.environ.get("NEO4J_USER", "neo4j"),
        "password": os.environ.get("NEO4J_PASSWORD", "password"),
        "database": os.environ.get("NEO4J_DATABASE", "neo4j"),
    }


async def main():
    cfg = _settings()
    store = Neo4jStore(cfg)
    if not store._driver:  # type: ignore[attr-defined]
        logger.error("neo4j driver not initialized, cfg=%s", cfg)
        sys.exit(1)

    tenant = "tenant_equiv"
    # clean DB
    with store._driver.session(database=cfg["database"]) as sess:  # type: ignore[attr-defined]
        sess.run("MATCH (n) DETACH DELETE n")

    # seed two entities
    await store.upsert_graph_v0(
        segments=[],
        evidences=[],
        utterances=[],
        entities=[Entity(id="entA", tenant_id=tenant, type="PERSON"), Entity(id="entB", tenant_id=tenant, type="PERSON")],
        events=[],
        places=[],
        time_slices=[],
        regions=[],
        states=[],
        knowledge=[],
        pending_equivs=[],
        edges=[],
    )

    equiv = EquivStore(store)
    pending = PendingEquiv(id="peq1", tenant_id=tenant, entity_id="entA", candidate_id="entB", confidence=0.9)
    equiv.upsert_pending(tenant_id=tenant, records=[pending])

    # approve
    res = equiv.approve(tenant_id=tenant, pending_id="peq1", reviewer="reviewer1")
    if res.get("merged", 0) != 1:
        logger.error("approve failed: %s", res)
        sys.exit(1)

    # verify EQUIV edge exists
    with store._driver.session(database=cfg["database"]) as sess:  # type: ignore[attr-defined]
        row = sess.run(
            "MATCH (:Entity {id:'entA', tenant_id:$t})-[r:EQUIV]->(:Entity {id:'entB', tenant_id:$t}) RETURN count(r) AS c",
            t=tenant,
        ).single()
        if not row or (row.get("c") or 0) < 1:
            logger.error("EQUIV edge not found after approve")
            sys.exit(1)

    logger.info("ALL TESTS PASSED (equiv pending -> approve -> EQUIV)")
    store.close()


if __name__ == "__main__":
    asyncio.run(main())
