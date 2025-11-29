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

    # 3. Prepare Test Data for Event Relations
    tenant_id = "test_tenant_event_rel"
    now = datetime.now(timezone.utc)
    
    # Create 3 sequential events in the same place
    events = []
    for i in range(3):
        events.append(Event(
            id=f"evt_{i}",
            tenant_id=tenant_id,
            summary=f"Event {i}",
            t_abs_start=now + timedelta(minutes=i*10),
            t_abs_end=now + timedelta(minutes=i*10 + 5),
            source="vlm"
        ))
        
    place = Place(
        id="place_common",
        tenant_id=tenant_id,
        name="Common Room",
        area_type="indoor"
    )
    
    # Link events to place
    edges = []
    for evt in events:
        edges.append(GraphEdge(
            src_id=evt.id, 
            dst_id=place.id, 
            rel_type="OCCURS_AT", 
            tenant_id=tenant_id, 
            src_type="Event", 
            dst_type="Place"
        ))

    # 4. Upsert Data
    logger.info("Upserting events and place...")
    await store.upsert_graph_v0(
        segments=[],
        evidences=[],
        entities=[],
        events=events,
        places=[place],
        time_slices=[],
        edges=edges
    )

    # 5. Build Relations
    logger.info("Building event relations...")
    result = await store.build_event_relations(tenant_id=tenant_id, create_causes=True)
    logger.info(f"Build result: {result}")
    
    assert result["next_event"] == 2  # evt_0->evt_1, evt_1->evt_2
    assert result["causes"] == 2      # Same place implies causes
    
    # 6. Verify Edges
    logger.info("Verifying created edges...")
    with store._driver.session(database="neo4j") as sess: # type: ignore
        # Check NEXT_EVENT
        res_next = sess.run(
            "MATCH (a:Event)-[r:NEXT_EVENT]->(b:Event) WHERE a.tenant_id=$t RETURN a.id, b.id, r.kind",
            t=tenant_id
        )
        next_edges = [dict(r) for r in res_next]
        logger.info(f"NEXT_EVENT edges: {len(next_edges)}")
        assert len(next_edges) == 2
        
        # Check CAUSES
        res_causes = sess.run(
            "MATCH (a:Event)-[r:CAUSES]->(b:Event) WHERE a.tenant_id=$t RETURN a.id, b.id, r.status",
            t=tenant_id
        )
        causes_edges = [dict(r) for r in res_causes]
        logger.info(f"CAUSES edges: {len(causes_edges)}")
        assert len(causes_edges) == 2

    store.close()
    logger.info("ALL TESTS PASSED")

if __name__ == "__main__":
    asyncio.run(main())
