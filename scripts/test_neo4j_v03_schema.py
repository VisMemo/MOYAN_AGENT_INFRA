import asyncio
import logging
import os
import sys
from datetime import datetime, timezone

from modules.memory.contracts.graph_models import (
    GraphEdge,
    Knowledge,
    SpatioTemporalRegion,
    State,
    TimeSlice,
    UtteranceEvidence,
    Entity,
    Event,
)
from modules.memory.infra.neo4j_store import Neo4jStore

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


def _settings_from_env() -> dict:
    return {
        "uri": os.environ.get("NEO4J_URI", "bolt://localhost:7687"),
        "user": os.environ.get("NEO4J_USER", "neo4j"),
        "password": os.environ.get("NEO4J_PASSWORD", "password"),
        "database": os.environ.get("NEO4J_DATABASE", "neo4j"),
    }


async def main() -> None:
    settings = _settings_from_env()
    store = Neo4jStore(settings)
    if not store._driver:  # type: ignore[attr-defined]
        logger.error("Failed to initialize Neo4j driver with settings=%s", settings)
        sys.exit(1)

    # fresh DB
    logger.info("Clearing database for v0.3 schema test...")
    with store._driver.session(database=settings["database"]) as sess:  # type: ignore[attr-defined]
        sess.run("MATCH (n) DETACH DELETE n")

    tenant_id = "tenant_v03"
    now = datetime.now(timezone.utc)

    # Nodes
    utter = UtteranceEvidence(
        id="utt1",
        tenant_id=tenant_id,
        raw_text="hello world",
        t_media_start=0.0,
        t_media_end=5.0,
        speaker_track_id="spk-1",
        asr_model_version="whisper-large",
        lang="en",
    )
    ent1 = Entity(id="ent1", tenant_id=tenant_id, type="PERSON", manual_name="Alice")
    ent2 = Entity(id="ent2", tenant_id=tenant_id, type="PERSON", manual_name="Alice clone")
    event = Event(id="ev1", tenant_id=tenant_id, summary="Alice speaks", t_abs_start=now, time_origin="physical")
    ts = TimeSlice(id="ts1", tenant_id=tenant_id, kind="media_window", t_media_start=0.0, t_media_end=10.0, time_origin="media")
    region = SpatioTemporalRegion(id="reg1", tenant_id=tenant_id, region_type="room", name="room-101")
    state = State(id="state1", tenant_id=tenant_id, subject_id="ent1", property="mood", value="happy", valid_from=now)
    knowledge = Knowledge(id="kn1", tenant_id=tenant_id, summary="Alice is happy", schema_version="v1")

    edges = [
        GraphEdge(
            src_id="utt1",
            dst_id="ent1",
            rel_type="SPOKEN_BY",
            tenant_id=tenant_id,
            src_type="UtteranceEvidence",
            dst_type="Entity",
            layer="fact",
        ),
        GraphEdge(
            src_id="ts1",
            dst_id="ev1",
            rel_type="TEMPORALLY_CONTAINS",
            tenant_id=tenant_id,
            src_type="TimeSlice",
            dst_type="Event",
            layer="fact",
        ),
        GraphEdge(
            src_id="reg1",
            dst_id="ent1",
            rel_type="SPATIALLY_CONTAINS",
            tenant_id=tenant_id,
            src_type="SpatioTemporalRegion",
            dst_type="Entity",
            layer="fact",
        ),
        GraphEdge(
            src_id="ent1",
            dst_id="state1",
            rel_type="HAS_STATE",
            tenant_id=tenant_id,
            dst_type="State",
            layer="fact",
        ),
        GraphEdge(
            src_id="kn1",
            dst_id="ev1",
            rel_type="DERIVED_FROM",
            tenant_id=tenant_id,
            src_type="Knowledge",
            layer="semantic",
        ),
        GraphEdge(
            src_id="ent1",
            dst_id="ent2",
            rel_type="EQUIV",
            tenant_id=tenant_id,
            layer="semantic",
        ),
    ]

    logger.info("Upserting v0.3 nodes and relations...")
    await store.upsert_graph_v0(
        segments=[],
        evidences=[],
        utterances=[utter],
        entities=[ent1, ent2],
        events=[event],
        places=[],
        time_slices=[ts],
        regions=[region],
        states=[state],
        knowledge=[knowledge],
        edges=edges,
    )

    logger.info("Verifying persisted nodes/edges...")
    with store._driver.session(database=settings["database"]) as sess:  # type: ignore[attr-defined]
        counts = {
            "utterances": sess.run("MATCH (n:UtteranceEvidence {tenant_id:$t}) RETURN count(n) AS c", t=tenant_id).single()["c"],
            "regions": sess.run("MATCH (n:SpatioTemporalRegion {tenant_id:$t}) RETURN count(n) AS c", t=tenant_id).single()["c"],
            "states": sess.run("MATCH (n:State {tenant_id:$t}) RETURN count(n) AS c", t=tenant_id).single()["c"],
            "knowledge": sess.run("MATCH (n:Knowledge {tenant_id:$t}) RETURN count(n) AS c", t=tenant_id).single()["c"],
            "time_slices": sess.run("MATCH (n:TimeSlice {tenant_id:$t}) RETURN count(n) AS c", t=tenant_id).single()["c"],
            "entities": sess.run("MATCH (n:Entity {tenant_id:$t}) RETURN count(n) AS c", t=tenant_id).single()["c"],
            "events": sess.run("MATCH (n:Event {tenant_id:$t}) RETURN count(n) AS c", t=tenant_id).single()["c"],
        }
        expected_nodes = {
            "utterances": 1,
            "regions": 1,
            "states": 1,
            "knowledge": 1,
            "time_slices": 1,
            "entities": 2,
            "events": 1,
        }
        for k, exp in expected_nodes.items():
            if counts[k] != exp:
                logger.error("Count mismatch for %s: expected %s got %s", k, exp, counts[k])
                sys.exit(1)

        rel_checks = {
            "SPOKEN_BY": "MATCH (:UtteranceEvidence {tenant_id:$t})-[:SPOKEN_BY]->(:Entity {tenant_id:$t}) RETURN count(*) AS c",
            "TEMPORALLY_CONTAINS": "MATCH (:TimeSlice {tenant_id:$t})-[:TEMPORALLY_CONTAINS]->(:Event {tenant_id:$t}) RETURN count(*) AS c",
            "SPATIALLY_CONTAINS": "MATCH (:SpatioTemporalRegion {tenant_id:$t})-[:SPATIALLY_CONTAINS]->(:Entity {tenant_id:$t}) RETURN count(*) AS c",
            "HAS_STATE": "MATCH (:Entity {tenant_id:$t})-[:HAS_STATE]->(:State {tenant_id:$t}) RETURN count(*) AS c",
            "DERIVED_FROM": "MATCH (:Knowledge {tenant_id:$t})-[:DERIVED_FROM]->(:Event {tenant_id:$t}) RETURN count(*) AS c",
            "EQUIV": "MATCH (:Entity {tenant_id:$t})-[:EQUIV]->(:Entity {tenant_id:$t}) RETURN count(*) AS c",
        }
        for rel, stmt in rel_checks.items():
            val = sess.run(stmt, t=tenant_id).single()["c"]
            if val < 1:
                logger.error("Relation %s missing or count=0", rel)
                sys.exit(1)

    store.close()
    logger.info("ALL TESTS PASSED (v0.3 schema)")


if __name__ == "__main__":
    asyncio.run(main())
