import asyncio
import logging
import sys
from datetime import datetime, timezone, timedelta

from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.contracts.graph_models import (
    MediaSegment, Evidence, Entity, Event, Place, TimeSlice, GraphEdge
)

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

async def main():
    # 1. Connect to Neo4j
    settings = {
        "uri": "bolt://localhost:7687",
        "user": "neo4j",
        "password": "zhaoxiang973100",
        "database": "neo4j"
    }
    
    logger.info("Connecting to Neo4j...")
    store = Neo4jStore(settings)
    
    # Verify connection
    if not store._driver:
        logger.error("Failed to initialize Neo4j driver.")
        sys.exit(1)
        
    # 2. Clear Database
    logger.info("Clearing database...")
    try:
        with store._driver.session(database="neo4j") as sess:
            sess.run("MATCH (n) DETACH DELETE n")
    except Exception as e:
        logger.error(f"Failed to clear database: {e}")
        sys.exit(1)

    # 3. Prepare Test Data for TimeSlices and Co-occurrence
    tenant_id = "test_tenant_timeslice"
    source_id = "video_long.mp4"
    
    # Create segments spanning multiple windows (window=3600s)
    # Seg 1: 0-10s (Window 0)
    # Seg 2: 3610-3620s (Window 1)
    segments = [
        MediaSegment(id="seg_0", tenant_id=tenant_id, source_id=source_id, t_media_start=0.0, t_media_end=10.0, modality="video"),
        MediaSegment(id="seg_1", tenant_id=tenant_id, source_id=source_id, t_media_start=3610.0, t_media_end=3620.0, modality="video")
    ]
    
    # Create entities and evidences
    # Ent A & B appear in Seg 0 (Window 0) -> Should co-occur
    # Ent C appears in Seg 1 (Window 1) -> Isolated
    ent_a = Entity(id="ent_a", tenant_id=tenant_id, type="person", manual_name="Alice")
    ent_b = Entity(id="ent_b", tenant_id=tenant_id, type="person", manual_name="Bob")
    ent_c = Entity(id="ent_c", tenant_id=tenant_id, type="person", manual_name="Charlie")
    
    evid_a = Evidence(id="ev_a", tenant_id=tenant_id, source_id=source_id, algorithm="face", algorithm_version="v1", confidence=0.9)
    evid_b = Evidence(id="ev_b", tenant_id=tenant_id, source_id=source_id, algorithm="face", algorithm_version="v1", confidence=0.9)
    evid_c = Evidence(id="ev_c", tenant_id=tenant_id, source_id=source_id, algorithm="face", algorithm_version="v1", confidence=0.9)
    
    edges = [
        # Seg 0 links
        GraphEdge(src_id="seg_0", dst_id="ev_a", rel_type="CONTAINS_EVIDENCE", tenant_id=tenant_id, src_type="MediaSegment", dst_type="Evidence"),
        GraphEdge(src_id="ev_a", dst_id="ent_a", rel_type="BELONGS_TO_ENTITY", tenant_id=tenant_id, src_type="Evidence", dst_type="Entity"),
        GraphEdge(src_id="seg_0", dst_id="ev_b", rel_type="CONTAINS_EVIDENCE", tenant_id=tenant_id, src_type="MediaSegment", dst_type="Evidence"),
        GraphEdge(src_id="ev_b", dst_id="ent_b", rel_type="BELONGS_TO_ENTITY", tenant_id=tenant_id, src_type="Evidence", dst_type="Entity"),
        
        # Seg 1 links
        GraphEdge(src_id="seg_1", dst_id="ev_c", rel_type="CONTAINS_EVIDENCE", tenant_id=tenant_id, src_type="MediaSegment", dst_type="Evidence"),
        GraphEdge(src_id="ev_c", dst_id="ent_c", rel_type="BELONGS_TO_ENTITY", tenant_id=tenant_id, src_type="Evidence", dst_type="Entity"),
    ]

    # 4. Upsert Data
    logger.info("Upserting segments, entities, evidences...")
    await store.upsert_graph_v0(
        segments=segments,
        evidences=[evid_a, evid_b, evid_c],
        entities=[ent_a, ent_b, ent_c],
        events=[],
        places=[],
        time_slices=[],
        edges=edges
    )

    # 5. Build TimeSlices
    logger.info("Building TimeSlices...")
    res_ts = await store.build_time_slices_from_segments(tenant_id=tenant_id, window_seconds=3600.0, source_id=source_id)
    logger.info(f"TimeSlice result: {res_ts}")
    assert res_ts["timeslices"] == 2
    assert res_ts["edges"] == 2 # 2 segments covered
    
    # 6. Build Co-occurrence
    logger.info("Building Co-occurrence...")
    res_co = await store.build_cooccurs_from_timeslices(tenant_id=tenant_id, min_weight=1.0)
    logger.info(f"Co-occur result: {res_co}")
    # Expect 1 pair: (Alice, Bob) in Window 0. Charlie is alone in Window 1.
    # Note: The query returns 'updated' count, which is number of relationships created/merged.
    # Since A-B is one pair, it might return 1 (A->B) or 2 (A->B, B->A) depending on implementation.
    # The current Cypher uses: MERGE (ea)-[r]-(eb) with a < b constraint, so it creates 1 undirected-like edge.
    # Debug: check graph state
    with store._driver.session(database="neo4j") as sess:
        # Check entities
        res_ent = sess.run("MATCH (e:Entity) WHERE e.tenant_id=$t RETURN e.id", t=tenant_id)
        logger.info(f"Entities: {[r['e.id'] for r in res_ent]}")
        
        # Check evidence links
        res_ev = sess.run("MATCH (s:MediaSegment)-[:CONTAINS_EVIDENCE]->(ev)-[:BELONGS_TO_ENTITY]->(en) WHERE s.tenant_id=$t RETURN s.id, ev.id, en.id", t=tenant_id)
        logger.info(f"Evidence paths: {[dict(r) for r in res_ev]}")
        
        # Check timeslice coverage
        res_cov = sess.run("MATCH (ts:TimeSlice)-[:COVERS_SEGMENT]->(s:MediaSegment) WHERE ts.tenant_id=$t RETURN ts.id, s.id", t=tenant_id)
        logger.info(f"TimeSlice coverage: {[dict(r) for r in res_cov]}")

    assert res_co["co_occurs"] == 1 

    # 7. Verify Graph
    logger.info("Verifying graph structure...")
    with store._driver.session(database="neo4j") as sess: # type: ignore
        # Check TimeSlices
        res_slices = sess.run("MATCH (t:TimeSlice) WHERE t.tenant_id=$t RETURN t.id, t.t_media_start", t=tenant_id)
        slices = [dict(r) for r in res_slices]
        logger.info(f"TimeSlices found: {len(slices)}")
        assert len(slices) == 2
        
        # Check CO_OCCURS_WITH
        res_rels = sess.run("MATCH (a:Entity)-[r:CO_OCCURS_WITH]->(b:Entity) WHERE r.tenant_id=$t RETURN a.id, b.id, r.weight", t=tenant_id)
        rels = [dict(r) for r in res_rels]
        logger.info(f"CO_OCCURS_WITH edges: {rels}")
        assert len(rels) == 1
        assert rels[0]["r.weight"] >= 1

    store.close()
    logger.info("ALL TESTS PASSED")

if __name__ == "__main__":
    asyncio.run(main())
