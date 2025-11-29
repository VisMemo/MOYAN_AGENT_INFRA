import asyncio
import logging
import sys
from datetime import datetime, timezone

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

    # 3. Prepare Test Data
    tenant_id = "test_tenant_001"
    now = datetime.now(timezone.utc)
    
    segment = MediaSegment(
        id="seg_001",
        tenant_id=tenant_id,
        source_id="video_001.mp4",
        t_media_start=0.0,
        t_media_end=10.0,
        modality="video"
    )
    
    entity = Entity(
        id="ent_001",
        tenant_id=tenant_id,
        type="person",
        manual_name="Alice"
    )
    
    place = Place(
        id="place_001",
        tenant_id=tenant_id,
        name="Living Room",
        area_type="indoor"
    )
    
    event = Event(
        id="evt_001",
        tenant_id=tenant_id,
        summary="Alice enters the room",
        t_abs_start=now,
        source="vlm"
    )
    
    timeslice = TimeSlice(
        id="ts_001",
        tenant_id=tenant_id,
        kind="scene",
        t_abs_start=now,
        granularity_level=1
    )
    
    edges = [
        GraphEdge(src_id=event.id, dst_id=segment.id, rel_type="SUMMARIZES", tenant_id=tenant_id, src_type="Event", dst_type="MediaSegment"),
        GraphEdge(src_id=event.id, dst_id=entity.id, rel_type="INVOLVES", tenant_id=tenant_id, src_type="Event", dst_type="Entity"),
        GraphEdge(src_id=event.id, dst_id=place.id, rel_type="OCCURS_AT", tenant_id=tenant_id, src_type="Event", dst_type="Place"),
        GraphEdge(src_id=timeslice.id, dst_id=event.id, rel_type="COVERS_EVENT", tenant_id=tenant_id, src_type="TimeSlice", dst_type="Event"),
        # v0.2 edge
        GraphEdge(src_id=timeslice.id, dst_id=segment.id, rel_type="COVERS_SEGMENT", tenant_id=tenant_id, src_type="TimeSlice", dst_type="MediaSegment")
    ]

    # 4. Upsert Data
    logger.info("Upserting data...")
    await store.upsert_graph_v0(
        segments=[segment],
        evidences=[],
        entities=[entity],
        events=[event],
        places=[place],
        time_slices=[timeslice],
        edges=edges
    )

    # 5. Verify Queries
    logger.info("Verifying queries...")
    
    # Segments
    segs = await store.query_segments_by_time(tenant_id=tenant_id, source_id="video_001.mp4")
    assert len(segs) == 1
    assert segs[0]["id"] == "seg_001"
    logger.info("Segments query: PASS")
    
    # Events
    evts_all = await store.query_events(tenant_id=tenant_id)
    logger.info(f"All events for tenant: {len(evts_all)}")
    if len(evts_all) > 0:
        logger.info(f"First event: {evts_all[0]}")

    evts = await store.query_events(tenant_id=tenant_id, entity_id="ent_001")
    logger.info(f"Events for ent_001: {len(evts)}")
    if len(evts) == 0:
        logger.error("No events found for ent_001")
        # Debug: check edges
        with store._driver.session(database="neo4j") as sess:
            res = sess.run("MATCH (e:Event)-[r:INVOLVES]->(n:Entity) RETURN e.id, n.id, r")
            edges_found = [dict(r) for r in res]
            logger.info(f"Existing INVOLVES edges: {edges_found}")
            
            # Check if nodes exist
            res_nodes = sess.run("MATCH (n) RETURN labels(n), n.id, n.tenant_id")
            logger.info(f"All nodes: {[dict(r) for r in res_nodes]}")
            
    assert len(evts) == 1
    assert evts[0]["id"] == "evt_001"
    assert "ent_001" in evts[0]["entity_ids"]
    logger.info("Events query: PASS")
    
    # Places (with TimeSlice filter)
    pls = await store.query_places(tenant_id=tenant_id, covers_timeslice="ts_001")
    assert len(pls) == 1
    assert pls[0]["id"] == "place_001"
    logger.info("Places query (TimeSlice filter): PASS")
    
    # TimeSlices
    tss = await store.query_time_slices(tenant_id=tenant_id, covers_event="evt_001")
    assert len(tss) == 1
    assert tss[0]["id"] == "ts_001"
    logger.info("TimeSlices query: PASS")

    store.close()
    logger.info("ALL TESTS PASSED")

if __name__ == "__main__":
    asyncio.run(main())
