import asyncio
import logging
import sys
from datetime import datetime, timezone, timedelta

from modules.memory.infra.neo4j_store import Neo4jStore
from modules.memory.application.graph_service import GraphService
from modules.memory.contracts.graph_models import (
    Entity,
    Event,
    Place,
    Evidence,
    GraphEdge,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


async def main() -> None:
    # Use the same local dev defaults as other Neo4j scripts
    settings = {
        "uri": "bolt://localhost:7687",
        "user": "neo4j",
        "password": "zhaoxiang973100",
        "database": "neo4j",
    }

    tenant_id = "test_tenant_explain"

    logger.info("Connecting to Neo4j for explain tests...")
    store = Neo4jStore(settings)
    if not store._driver:
        logger.error("Failed to initialize Neo4j driver")
        sys.exit(1)

    # Clear database for a clean scenario
    logger.info("Clearing database...")
    try:
        with store._driver.session(database=settings["database"]) as sess:  # type: ignore[attr-defined]
            sess.run("MATCH (n) DETACH DELETE n")
    except Exception as exc:  # pragma: no cover - dev helper
        logger.error("Failed to clear database: %s", exc)
        sys.exit(1)

    now = datetime.now(timezone.utc)

    # --- Construct a minimal graph for explain_first_meeting / explain_event_evidence ---
    me = Entity(id="me", tenant_id=tenant_id, type="PERSON", manual_name="Me")
    alice = Entity(id="alice", tenant_id=tenant_id, type="PERSON", manual_name="Alice")
    place = Place(id="place-1", tenant_id=tenant_id, name="Lobby", area_type="indoor")

    first_event = Event(
        id="event-first-meeting",
        tenant_id=tenant_id,
        summary="First time meeting Alice in lobby",
        t_abs_start=now - timedelta(hours=1),
        t_abs_end=now - timedelta(hours=1, minutes=-5),
        source="test",
    )
    later_event = Event(
        id="event-later-meeting",
        tenant_id=tenant_id,
        summary="Later meeting elsewhere",
        t_abs_start=now,
        t_abs_end=now + timedelta(minutes=5),
        source="test",
    )

    evd = Evidence(
        id="ev-1",
        tenant_id=tenant_id,
        source_id="video_1.mp4",
        algorithm="face",
        algorithm_version="v1",
        confidence=0.9,
    )

    edges = [
        # First event: both me and Alice, occurs at place, supported by evidence
        GraphEdge(
            src_id=first_event.id,
            dst_id=me.id,
            rel_type="INVOLVES",
            tenant_id=tenant_id,
            src_type="Event",
            dst_type="Entity",
        ),
        GraphEdge(
            src_id=first_event.id,
            dst_id=alice.id,
            rel_type="INVOLVES",
            tenant_id=tenant_id,
            src_type="Event",
            dst_type="Entity",
        ),
        GraphEdge(
            src_id=first_event.id,
            dst_id=place.id,
            rel_type="OCCURS_AT",
            tenant_id=tenant_id,
            src_type="Event",
            dst_type="Place",
        ),
        GraphEdge(
            src_id=first_event.id,
            dst_id=evd.id,
            rel_type="SUPPORTED_BY",
            tenant_id=tenant_id,
            src_type="Event",
            dst_type="Evidence",
        ),
        # Later event: only me, so it should not be selected as first_meeting
        GraphEdge(
            src_id=later_event.id,
            dst_id=me.id,
            rel_type="INVOLVES",
            tenant_id=tenant_id,
            src_type="Event",
            dst_type="Entity",
        ),
    ]

    logger.info("Upserting explain test graph...")
    await store.upsert_graph_v0(
        segments=[],
        evidences=[evd],
        utterances=[],
        entities=[me, alice],
        events=[first_event, later_event],
        places=[place],
        time_slices=[],
        regions=[],
        states=[],
        knowledge=[],
        pending_equivs=[],
        edges=edges,
    )

    svc = GraphService(store)

    # --- Verify explain_first_meeting ---
    fm = await svc.explain_first_meeting(tenant_id=tenant_id, me_id="me", other_id="alice")
    assert fm["found"] is True, "expected first meeting to be found"
    assert fm["event_id"] == "event-first-meeting", fm
    assert fm["place_id"] == "place-1", fm
    assert "ev-1" in fm["evidence_ids"], fm
    logger.info("explain_first_meeting: PASS -> %s", fm)

    # --- Verify explain_event_evidence ---
    ev_expl = await svc.explain_event_evidence(tenant_id=tenant_id, event_id="event-first-meeting")
    assert ev_expl["event"]["id"] == "event-first-meeting", ev_expl
    ent_ids = {e["id"] for e in ev_expl["entities"]}
    assert {"me", "alice"}.issubset(ent_ids), ev_expl
    place_ids = {p["id"] for p in ev_expl["places"]}
    assert "place-1" in place_ids, ev_expl
    ev_ids = {e["id"] for e in ev_expl["evidences"]}
    assert "ev-1" in ev_ids, ev_expl
    logger.info("explain_event_evidence: PASS -> %s", ev_expl)

    logger.info("ALL TESTS PASSED (explain_first_meeting + explain_event_evidence)")


if __name__ == "__main__":
    asyncio.run(main())

