from __future__ import annotations

from typing import Any, Dict, List, Optional, Tuple, Callable, Iterable
from datetime import datetime, timezone
from modules.memory.contracts.memory_models import MemoryEntry, Edge
from modules.memory.contracts.graph_models import (
    MediaSegment,
    Evidence as GraphEvidence,
    Entity as GraphEntity,
    Event as GraphEvent,
    Place as GraphPlace,
    GraphEdge,
)
import logging


class Neo4jStore:
    """Neo4j 图存储门面（接口雏形，待实现）。

    预期 settings：
    {
      "uri": "bolt://127.0.0.1:7687", "user": "neo4j", "password": "...",
      "vector_index": {"enabled": True, "metric": "cosine", "dims": {"text": 1536}}
    }

    TODO：实现连接、节点/关系 MERGE、向量属性/索引配置与 health。
    当前为占位实现。
    """

    def __init__(self, settings: Dict[str, Any] | None = None) -> None:
        self.settings = settings or {}
        self._driver = None
        self._database = str(self.settings.get("database", "neo4j"))
        self._closed: bool = False
        # reliability/circuit-breaker
        rel = (self.settings.get("reliability") or {}) if isinstance(self.settings.get("reliability"), dict) else {}
        self._cb_failure_threshold = int(rel.get("circuit_breaker", {}).get("failure_threshold", 5))
        self._cb_cooldown_s = int(rel.get("circuit_breaker", {}).get("cooldown_seconds", 30))
        self._cb_fail_count = 0
        self._cb_open_until = 0.0
        self._logger = logging.getLogger(__name__)
        self._tz_utc = timezone.utc
        try:
            import os
            from neo4j import GraphDatabase  # type: ignore

            uri = os.path.expandvars(str(self.settings.get("uri") or ""))
            user = os.path.expandvars(str(self.settings.get("user") or ""))
            password = os.path.expandvars(str(self.settings.get("password") or ""))

            if uri and user and password:
                def _make(uri_str: str):
                    try:
                        encrypted = bool(self.settings.get("encrypted", False))
                        return GraphDatabase.driver(uri_str, auth=(user, password), encrypted=encrypted)
                    except Exception:
                        return None
                drv = _make(uri)
                # fallback: switch scheme between bolt:// and neo4j://
                if drv is None:
                    if uri.startswith("bolt://"):
                        drv = _make("neo4j://" + uri[len("bolt://"):])
                    elif uri.startswith("neo4j://"):
                        drv = _make("bolt://" + uri[len("neo4j://"):])
                self._driver = drv
                # Try to ensure base schema; ignore any error here to avoid dropping driver
                if self._driver is not None:
                    try:
                        self._ensure_v0_schema()
                    except Exception:
                        pass
        except Exception:
            # keep unconfigured state
            self._driver = None

    def _ensure_v0_schema(self) -> None:
        """Create minimal constraints/indexes for Graph v0.1 nodes.

        Best-effort: failures are swallowed to avoid blocking startup.
        """

        if not self._driver:
            return
        try:
            with self._driver.session(database=self._database) as sess:  # type: ignore[attr-defined]
                statements = [
                    "CREATE CONSTRAINT media_segment_id IF NOT EXISTS FOR (n:MediaSegment) REQUIRE n.id IS UNIQUE",
                    "CREATE CONSTRAINT evidence_id IF NOT EXISTS FOR (n:Evidence) REQUIRE n.id IS UNIQUE",
                    "CREATE CONSTRAINT entity_id IF NOT EXISTS FOR (n:Entity) REQUIRE n.id IS UNIQUE",
                    "CREATE CONSTRAINT event_id IF NOT EXISTS FOR (n:Event) REQUIRE n.id IS UNIQUE",
                    "CREATE CONSTRAINT place_id IF NOT EXISTS FOR (n:Place) REQUIRE n.id IS UNIQUE",
                    "CREATE INDEX media_segment_tenant_time IF NOT EXISTS FOR (n:MediaSegment) ON (n.tenant_id, n.source_id, n.t_media_start, n.t_media_end)",
                ]
                for stmt in statements:
                    try:
                        sess.run(stmt)
                    except Exception as exc:
                        self._logger.warning(
                            "neo4j.schema.ensure.statement_failed",
                            extra={
                                "event": "neo4j.schema.ensure",
                                "statement": stmt,
                                "status": "error",
                                "reason": str(exc),
                            },
                        )
                        continue
        except Exception as exc:
            self._logger.warning(
                "neo4j.schema.ensure.failed",
                extra={"event": "neo4j.schema.ensure", "status": "error", "reason": str(exc)},
                exc_info=True,
            )
            return

    # ---- Lifecycle management ----
    def close(self) -> None:
        """Close underlying Neo4j driver if present; idempotent."""
        if getattr(self, "_closed", False):
            return
        try:
            if self._driver is not None:
                try:
                    self._driver.close()  # type: ignore[attr-defined]
                except Exception:
                    pass
        finally:
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()
        return False

    # ---- Graph v0.1 primitives ----
    async def upsert_graph_v0(
        self,
        *,
        segments: List[MediaSegment],
        evidences: List[GraphEvidence],
        entities: List[GraphEntity],
        events: List[GraphEvent],
        places: List[GraphPlace],
        edges: List[GraphEdge],
    ) -> None:
        """Batch MERGE v0.1 nodes/edges with tenant/time invariants.

        - Uses typed labels per schema.
        - Edges are grouped by rel_type to enforce source/target labels.
        """

        import time as _t

        if self._cb_open_until and _t.time() < self._cb_open_until:
            return None
        if not self._driver:
            return None

        # Convert models to plain dicts for Neo4j driver
        seg_dicts = [s.model_dump() for s in segments]
        evid_dicts = [e.model_dump() for e in evidences]
        ent_dicts = [e.model_dump() for e in entities]
        evt_dicts = [e.model_dump() for e in events]
        plc_dicts = [p.model_dump() for p in places]
        edge_dicts = [e.model_dump() for e in edges]

        try:
            with self._driver.session(database=self._database) as sess:  # type: ignore[attr-defined]
                # Nodes
                if seg_dicts:
                    sess.run(
                        """
                        UNWIND $segments AS s
                        MERGE (n:MediaSegment {id: s.id})
                        SET n.tenant_id = s.tenant_id,
                            n.source_id = s.source_id,
                            n.t_media_start = s.t_media_start,
                            n.t_media_end = s.t_media_end,
                            n.recorded_at = s.recorded_at,
                            n.has_physical_time = s.has_physical_time,
                            n.time_origin = s.time_origin,
                            n.duration_seconds = s.duration_seconds,
                            n.vector_id = s.vector_id,
                            n.thumbnail_ref = s.thumbnail_ref,
                            n.modality = s.modality
                        """,
                        segments=seg_dicts,
                    )
                if evid_dicts:
                    sess.run(
                        """
                        UNWIND $evidences AS e
                        MERGE (n:Evidence {id: e.id})
                        SET n.tenant_id = e.tenant_id,
                            n.source_id = e.source_id,
                            n.algorithm = e.algorithm,
                            n.algorithm_version = e.algorithm_version,
                            n.confidence = e.confidence,
                            n.embedding_ref = e.embedding_ref,
                            n.bbox = e.bbox,
                            n.offset_in_segment = e.offset_in_segment,
                            n.text = e.text,
                            n.utterance_id = e.utterance_id,
                            n.span_start = e.span_start,
                            n.span_end = e.span_end,
                            n.subtype = e.subtype
                        """,
                        evidences=evid_dicts,
                    )
                if ent_dicts:
                    sess.run(
                        """
                        UNWIND $entities AS e
                        MERGE (n:Entity {id: e.id})
                        SET n.tenant_id = e.tenant_id,
                            n.type = e.type,
                            n.cluster_label = e.cluster_label,
                            n.manual_name = e.manual_name,
                            n.created_at = e.created_at,
                            n.updated_at = e.updated_at
                        """,
                        entities=ent_dicts,
                    )
                if evt_dicts:
                    sess.run(
                        """
                        UNWIND $events AS e
                        MERGE (n:Event {id: e.id})
                        SET n.tenant_id = e.tenant_id,
                            n.summary = e.summary,
                            n.t_abs_start = e.t_abs_start,
                            n.t_abs_end = e.t_abs_end,
                            n.time_origin = e.time_origin,
                            n.importance = e.importance,
                            n.source = e.source
                        """,
                        events=evt_dicts,
                    )
                if plc_dicts:
                    sess.run(
                        """
                        UNWIND $places AS p
                        MERGE (n:Place {id: p.id})
                        SET n.tenant_id = p.tenant_id,
                            n.name = p.name,
                            n.geo_location = p.geo_location,
                            n.floor = p.floor,
                            n.area_type = p.area_type
                        """,
                        places=plc_dicts,
                    )

                if edge_dicts:
                    grouped: Dict[str, List[Dict[str, Any]]] = {}
                    for e in edge_dicts:
                        grouped.setdefault(str(e.get("rel_type")), []).append(e)

                    rel_label = {
                        "NEXT_SEGMENT": ("MediaSegment", "MediaSegment"),
                        "CONTAINS_EVIDENCE": ("MediaSegment", "Evidence"),
                        "BELONGS_TO_ENTITY": ("Evidence", "Entity"),
                        "SUMMARIZES": ("Event", "MediaSegment"),
                        "INVOLVES": ("Event", "Entity"),
                        "OCCURS_AT": ("Event", "Place"),
                    }

                    for rel, batch in grouped.items():
                        if rel not in rel_label:
                            continue
                        src_label, dst_label = rel_label[rel]
                        cypher = (
                            f"UNWIND $edges AS e "
                            f"MERGE (s:{src_label} {{id: e.src_id}}) "
                            f"MERGE (d:{dst_label} {{id: e.dst_id}}) "
                            f"MERGE (s)-[r:{rel}]->(d) "
                            "SET r.tenant_id = e.tenant_id "
                            "SET r.confidence = coalesce(e.confidence, r.confidence) "
                            "SET r.role = coalesce(e.role, r.role) "
                        )
                        sess.run(cypher, edges=batch)

            self._cb_fail_count = 0
        except Exception as e:
            self._cb_fail_count += 1
            try:
                self._logger.error(
                    "neo4j.upsert_graph_v0.error",
                    extra={
                        "event": "neo4j.upsert_graph_v0.error",
                        "entity": "graph",
                        "verb": "merge",
                        "status": "error",
                        "reason": str(e),
                    },
                    exc_info=True,
                )
            except Exception:
                pass
            if self._cb_fail_count >= max(1, self._cb_failure_threshold):
                self._cb_open_until = _t.time() + max(1, self._cb_cooldown_s)
        return None

    async def query_segments_by_time(
        self,
        *,
        tenant_id: str,
        source_id: Optional[str] = None,
        start: Optional[float] = None,
        end: Optional[float] = None,
        modality: Optional[str] = None,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        import time as _t

        if self._cb_open_until and _t.time() < self._cb_open_until:
            return []
        if not self._driver:
            return []

        filters = ["s.tenant_id = $tenant"]
        params: Dict[str, Any] = {"tenant": tenant_id, "limit": int(limit)}
        if source_id:
            filters.append("s.source_id = $source_id")
            params["source_id"] = source_id
        if start is not None:
            filters.append("s.t_media_start >= $start")
            params["start"] = float(start)
        if end is not None:
            filters.append("s.t_media_end <= $end")
            params["end"] = float(end)
        if modality:
            filters.append("s.modality = $modality")
            params["modality"] = modality

        where_clause = " AND ".join(filters)
        cypher = (
            "MATCH (s:MediaSegment) "
            f"WHERE {where_clause} "
            "RETURN s.id AS id, s.source_id AS source_id, s.t_media_start AS t_media_start, s.t_media_end AS t_media_end, s.modality AS modality, s.has_physical_time AS has_physical_time, s.time_origin AS time_origin "
            "ORDER BY s.t_media_start ASC LIMIT $limit"
        )

        try:
            with self._driver.session(database=self._database) as sess:  # type: ignore[attr-defined]
                rows = sess.run(cypher, **params)
                return [dict(row) for row in rows]
        except Exception:
            return []


    def _dt_to_iso(self, val: Any) -> Optional[str]:
        try:
            if val is None:
                return None
            to_native = getattr(val, "to_native", None)
            if callable(to_native):
                val = to_native()
            if isinstance(val, datetime):
                if val.tzinfo is None:
                    val = val.replace(tzinfo=self._tz_utc)
                return val.isoformat()
            if isinstance(val, str):
                return val
            return str(val)
        except Exception:
            return None

    async def query_events(
        self,
        *,
        tenant_id: str,
        segment_id: Optional[str] = None,
        entity_id: Optional[str] = None,
        place_id: Optional[str] = None,
        source_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        import time as _t

        if self._cb_open_until and _t.time() < self._cb_open_until:
            return []
        if not self._driver:
            return []

        cypher = """
MATCH (ev:Event)
WHERE ev.tenant_id = $tenant
OPTIONAL MATCH (ev)-[:SUMMARIZES]->(seg:MediaSegment)
OPTIONAL MATCH (ev)-[:INVOLVES]->(ent:Entity)
OPTIONAL MATCH (ev)-[:OCCURS_AT]->(pl:Place)
WITH ev, seg, collect(DISTINCT ent.id) AS entity_ids, collect(DISTINCT pl.id) AS place_ids
WHERE ($segment_id IS NULL OR (seg IS NOT NULL AND seg.id = $segment_id))
  AND ($source_id IS NULL OR (seg IS NOT NULL AND seg.source_id = $source_id))
  AND ($entity_id IS NULL OR ANY(x IN entity_ids WHERE x = $entity_id))
  AND ($place_id IS NULL OR ANY(x IN place_ids WHERE x = $place_id))
RETURN ev AS event,
       seg.id AS segment_id,
       seg.source_id AS source_id,
       entity_ids,
       place_ids
ORDER BY coalesce(ev.t_abs_start, datetime({epochMillis: 0})) ASC
LIMIT $limit
"""
        try:
            with self._driver.session(database=self._database) as sess:  # type: ignore[attr-defined]
                rows = sess.run(
                    cypher,
                    tenant=tenant_id,
                    segment_id=segment_id,
                    entity_id=entity_id,
                    place_id=place_id,
                    source_id=source_id,
                    limit=int(limit),
                )
                items: List[Dict[str, Any]] = []
                for row in rows:
                    event = row.get("event")
                    seg_id = row.get("segment_id")
                    src_id = row.get("source_id")
                    entity_ids = row.get("entity_ids") or []
                    place_ids = row.get("place_ids") or []
                    data: Dict[str, Any] = {
                        "segment_id": seg_id,
                        "source_id": src_id,
                        "entity_ids": list(entity_ids),
                        "place_ids": list(place_ids),
                    }
                    if event:
                        props = dict(event)
                        data.update(
                            {
                                "id": props.get("id"),
                                "summary": props.get("summary"),
                                "time_origin": props.get("time_origin"),
                                "importance": props.get("importance"),
                                "source": props.get("source"),
                                "t_abs_start": self._dt_to_iso(props.get("t_abs_start")),
                                "t_abs_end": self._dt_to_iso(props.get("t_abs_end")),
                            }
                        )
                    items.append(data)
                return items
        except Exception:
            return []

    async def query_places(
        self,
        *,
        tenant_id: str,
        name: Optional[str] = None,
        segment_id: Optional[str] = None,
        limit: int = 100,
    ) -> List[Dict[str, Any]]:
        import time as _t

        if self._cb_open_until and _t.time() < self._cb_open_until:
            return []
        if not self._driver:
            return []

        cypher = """
MATCH (pl:Place)
WHERE pl.tenant_id = $tenant
OPTIONAL MATCH (ev:Event {tenant_id: $tenant})-[:OCCURS_AT]->(pl)
OPTIONAL MATCH (ev)-[:SUMMARIZES]->(seg:MediaSegment)
WITH pl,
     collect(DISTINCT seg.id) AS segment_ids,
     collect(DISTINCT seg.source_id) AS source_ids
WHERE ($name IS NULL OR toLower(pl.name) CONTAINS toLower($name))
  AND ($segment_id IS NULL OR ANY(x IN segment_ids WHERE x = $segment_id))
RETURN pl AS place,
       segment_ids,
       source_ids
ORDER BY pl.name ASC
LIMIT $limit
"""
        try:
            with self._driver.session(database=self._database) as sess:  # type: ignore[attr-defined]
                rows = sess.run(
                    cypher,
                    tenant=tenant_id,
                    name=name,
                    segment_id=segment_id,
                    limit=int(limit),
                )
                items: List[Dict[str, Any]] = []
                for row in rows:
                    place = row.get("place")
                    seg_ids = [s for s in (row.get("segment_ids") or []) if s is not None]
                    src_ids = [s for s in (row.get("source_ids") or []) if s is not None]
                    data: Dict[str, Any] = {
                        "segment_ids": list(seg_ids),
                        "source_ids": src_ids,
                    }
                    if place:
                        props = dict(place)
                        data.update(
                            {
                                "id": props.get("id"),
                                "name": props.get("name"),
                                "geo_location": props.get("geo_location"),
                                "area_type": props.get("area_type"),
                            }
                        )
                    items.append(data)
                return items
        except Exception:
            return []

    async def query_event_detail(
        self,
        *,
        tenant_id: str,
        event_id: str,
    ) -> Dict[str, Any]:
        import time as _t

        if self._cb_open_until and _t.time() < self._cb_open_until:
            return {}
        if not self._driver:
            return {}

        cypher = """
MATCH (ev:Event {id: $event_id, tenant_id: $tenant})
OPTIONAL MATCH (ev)-[:SUMMARIZES]->(seg:MediaSegment)
OPTIONAL MATCH (ev)-[:INVOLVES]->(ent:Entity)
OPTIONAL MATCH (ev)-[:OCCURS_AT]->(pl:Place)
RETURN ev AS event,
       collect(DISTINCT seg) AS segments,
       collect(DISTINCT ent.id) AS entity_ids,
       collect(DISTINCT pl) AS places
"""
        try:
            with self._driver.session(database=self._database) as sess:  # type: ignore[attr-defined]
                row = sess.run(cypher, tenant=tenant_id, event_id=event_id).single()
                if not row:
                    return {}
                ev = row.get("event")
                if not ev:
                    return {}
                data: Dict[str, Any] = dict(ev)
                segs = []
                for seg in row.get("segments") or []:
                    if seg:
                        props = dict(seg)
                        segs.append(
                            {
                                "id": props.get("id"),
                                "source_id": props.get("source_id"),
                                "t_media_start": props.get("t_media_start"),
                                "t_media_end": props.get("t_media_end"),
                            }
                        )
                places = []
                for place in row.get("places") or []:
                    if place:
                        props = dict(place)
                        places.append(
                            {
                                "id": props.get("id"),
                                "name": props.get("name"),
                                "area_type": props.get("area_type"),
                            }
                        )
                data.update(
                    {
                        "segments": segs,
                        "entity_ids": list(row.get("entity_ids") or []),
                        "places": places,
                    }
                )
                return data
        except Exception:
            return {}

    async def query_place_detail(
        self,
        *,
        tenant_id: str,
        place_id: str,
    ) -> Dict[str, Any]:
        import time as _t

        if self._cb_open_until and _t.time() < self._cb_open_until:
            return {}
        if not self._driver:
            return {}

        cypher = """
MATCH (pl:Place {id: $place_id, tenant_id: $tenant})
OPTIONAL MATCH (ev:Event {tenant_id: $tenant})-[:OCCURS_AT]->(pl)
OPTIONAL MATCH (ev)-[:SUMMARIZES]->(seg:MediaSegment)
RETURN pl AS place,
       collect(DISTINCT ev.id) AS event_ids,
       collect(DISTINCT seg) AS segments
"""
        try:
            with self._driver.session(database=self._database) as sess:  # type: ignore[attr-defined]
                row = sess.run(cypher, tenant=tenant_id, place_id=place_id).single()
                if not row:
                    return {}
                place = row.get("place")
                if not place:
                    return {}
                data = dict(place)
                segs = []
                for seg in row.get("segments") or []:
                    if seg:
                        props = dict(seg)
                        segs.append(
                            {
                                "id": props.get("id"),
                                "source_id": props.get("source_id"),
                                "t_media_start": props.get("t_media_start"),
                                "t_media_end": props.get("t_media_end"),
                            }
                        )
                data.update(
                    {
                        "event_ids": list(row.get("event_ids") or []),
                        "segments": segs,
                    }
                )
                return data
        except Exception:
            return {}

    async def query_entity_timeline(
        self,
        *,
        tenant_id: str,
        entity_id: str,
        limit: int = 200,
    ) -> List[Dict[str, Any]]:
        import time as _t

        if self._cb_open_until and _t.time() < self._cb_open_until:
            return []
        if not self._driver:
            return []

        cypher = (
            "MATCH (s:MediaSegment)-[:CONTAINS_EVIDENCE]->(ev:Evidence)-[:BELONGS_TO_ENTITY]->(ent:Entity {id: $entity_id, tenant_id: $tenant}) "
            "WHERE ev.tenant_id = $tenant AND s.tenant_id = $tenant "
            "RETURN s.id AS segment_id, s.source_id AS source_id, s.t_media_start AS t_media_start, s.t_media_end AS t_media_end, ev.id AS evidence_id, ev.offset_in_segment AS offset_in_segment, ev.subtype AS evidence_subtype "
            "ORDER BY s.t_media_start ASC LIMIT $limit"
        )
        try:
            with self._driver.session(database=self._database) as sess:  # type: ignore[attr-defined]
                rows = sess.run(cypher, tenant=tenant_id, entity_id=entity_id, limit=int(limit))
                return [dict(row) for row in rows]
        except Exception:
            return []

    async def merge_nodes_edges(self, entries: List[MemoryEntry], edges: Optional[List[Edge]] = None) -> None:
        import time as _t
        if self._cb_open_until and _t.time() < self._cb_open_until:
            return None
        if not self._driver:
            return None
        def _label_for(e: MemoryEntry) -> str:
            if e.kind == "episodic":
                return "Episodic"
            if e.kind == "semantic":
                if e.modality == "image":
                    return "Image"
                if e.modality == "audio":
                    return "Voice"
                if e.modality == "structured":
                    return "Structured"
                return "Semantic"
            return "Node"

        try:
            with self._driver.session() as sess:
                did_work = False
                # Merge nodes
                for e in entries:
                    if not e.id:
                        continue
                    did_work = True
                    label = _label_for(e)
                    text = e.contents[0] if e.contents else None
                    md = dict(e.metadata)
                    # Merge node with Entity label and properties, then apply type label backfill
                    sess.run(
                        f"MERGE (n:Entity {{id: $id}}) SET n.kind=$kind, n.modality=$modality, n.text=$text, n.source=$source, n.timestamp=$ts, n.clip_id=$clip, "
                        "n.memory_domain=$domain, n.run_id=$run, n.user_id=$uids, n.memory_scope=$scope "
                        # label backfill for node
                        "FOREACH (_ IN CASE WHEN $kind = 'episodic' THEN [1] ELSE [] END | SET n:Episodic) "
                        "FOREACH (_ IN CASE WHEN $kind = 'semantic' AND $modality = 'image' THEN [1] ELSE [] END | SET n:Image) "
                        "FOREACH (_ IN CASE WHEN $kind = 'semantic' AND $modality = 'audio' THEN [1] ELSE [] END | SET n:Voice) "
                        "FOREACH (_ IN CASE WHEN $kind = 'semantic' AND $modality = 'structured' THEN [1] ELSE [] END | SET n:Structured) "
                        "FOREACH (_ IN CASE WHEN $kind = 'semantic' AND NOT $modality IN ['image','audio','structured'] THEN [1] ELSE [] END | SET n:Semantic) ",
                        id=e.id,
                        kind=e.kind,
                        modality=e.modality,
                        text=text,
                        source=md.get("source"),
                        ts=md.get("timestamp"),
                        clip=md.get("clip_id"),
                        domain=md.get("memory_domain"),
                        run=md.get("run_id"),
                        uids=md.get("user_id"),
                        scope=md.get("memory_scope"),
                    )
                # Merge relations
                if edges:
                    for ed in edges:
                        did_work = True
                        w = ed.weight if ed.weight is not None else 1.0
                        rel = ed.rel_type.upper()
                        sess.run(
                            f"MERGE (s:Entity {{id:$src}}) MERGE (d:Entity {{id:$dst}}) "
                            f"MERGE (s)-[r:{rel}]->(d) "
                            "SET r.weight = coalesce(r.weight, 0.0) + $w",
                            src=ed.src_id,
                            dst=ed.dst_id,
                            w=float(w),
                        )
                # If nothing was written (e.g., all entries missing id and no edges), run a no-op ping
                # to surface driver/session errors for observability.
                if not did_work:
                    sess.run("RETURN 1 AS ok")
            self._cb_fail_count = 0
        except Exception as e:
            self._cb_fail_count += 1
            # Always emit a plain root error for test harness capture
            try:
                import logging as _rootlog
                _rootlog.error("neo4j.merge_nodes_edges.error")
            except Exception:
                pass
            # Structured logs (module + root) best-effort
            try:
                self._logger.error(
                    "neo4j.merge_nodes_edges.error",
                    extra={
                        "event": "neo4j.merge_nodes_edges.error",
                        "entity": "graph",
                        "verb": "merge",
                        "status": "error",
                        "reason": str(e),
                    },
                    exc_info=True,
                )
                import logging as _rootlog
                try:
                    _rootlog.error(
                        "neo4j.merge_nodes_edges.error",
                        extra={
                            "event": "neo4j.merge_nodes_edges.error",
                            "entity": "graph",
                            "verb": "merge",
                            "status": "error",
                            "reason": str(e),
                        },
                        exc_info=True,
                    )
                except Exception:
                    pass
            except Exception:
                pass
            if self._cb_fail_count >= max(1, self._cb_failure_threshold):
                self._cb_open_until = _t.time() + max(1, self._cb_cooldown_s)
        return None

    async def merge_rel(self, src_id: str, dst_id: str, rel_type: str, *, weight: Optional[float] = None) -> None:
        import time as _t
        if self._cb_open_until and _t.time() < self._cb_open_until:
            return None
        if not self._driver:
            return None
        w = weight if weight is not None else 1.0
        rel = rel_type.upper()
        try:
            with self._driver.session() as sess:
                # Merge relation and ensure source/target nodes carry proper type labels if kind/modality present
                q = (
                    f"MERGE (s:Entity {{id:$src}}) "
                    f"MERGE (d:Entity {{id:$dst}}) "
                    f"MERGE (s)-[r:{rel}]->(d) "
                    "SET r.weight = coalesce(r.weight, 0.0) + $w "
                    # label backfill for s
                    "FOREACH (_ IN CASE WHEN coalesce(s.kind,'') = 'episodic' THEN [1] ELSE [] END | SET s:Episodic) "
                    "FOREACH (_ IN CASE WHEN coalesce(s.kind,'') = 'semantic' AND coalesce(s.modality,'') = 'image' THEN [1] ELSE [] END | SET s:Image) "
                    "FOREACH (_ IN CASE WHEN coalesce(s.kind,'') = 'semantic' AND coalesce(s.modality,'') = 'audio' THEN [1] ELSE [] END | SET s:Voice) "
                    "FOREACH (_ IN CASE WHEN coalesce(s.kind,'') = 'semantic' AND coalesce(s.modality,'') = 'structured' THEN [1] ELSE [] END | SET s:Structured) "
                    "FOREACH (_ IN CASE WHEN coalesce(s.kind,'') = 'semantic' AND NOT coalesce(s.modality,'') IN ['image','audio','structured'] THEN [1] ELSE [] END | SET s:Semantic) "
                    # label backfill for d
                    "FOREACH (_ IN CASE WHEN coalesce(d.kind,'') = 'episodic' THEN [1] ELSE [] END | SET d:Episodic) "
                    "FOREACH (_ IN CASE WHEN coalesce(d.kind,'') = 'semantic' AND coalesce(d.modality,'') = 'image' THEN [1] ELSE [] END | SET d:Image) "
                    "FOREACH (_ IN CASE WHEN coalesce(d.kind,'') = 'semantic' AND coalesce(d.modality,'') = 'audio' THEN [1] ELSE [] END | SET d:Voice) "
                    "FOREACH (_ IN CASE WHEN coalesce(d.kind,'') = 'semantic' AND coalesce(d.modality,'') = 'structured' THEN [1] ELSE [] END | SET d:Structured) "
                    "FOREACH (_ IN CASE WHEN coalesce(d.kind,'') = 'semantic' AND NOT coalesce(d.modality,'') IN ['image','audio','structured'] THEN [1] ELSE [] END | SET d:Semantic) "
                )
                sess.run(q, src=src_id, dst=dst_id, w=float(w))
            self._cb_fail_count = 0
        except Exception as e:
            self._cb_fail_count += 1
            # Always emit a plain root error for test harness capture
            try:
                import logging as _rootlog
                _rootlog.error("neo4j.merge_rel.error")
            except Exception:
                pass
            # Structured logs (module + root) best-effort
            try:
                self._logger.error(
                    "neo4j.merge_rel.error",
                    extra={
                        "event": "neo4j.merge_rel.error",
                        "entity": "graph",
                        "verb": "merge_rel",
                        "status": "error",
                        "src": src_id,
                        "dst": dst_id,
                        "rel": rel_type,
                        "reason": str(e),
                    },
                    exc_info=True,
                )
                import logging as _rootlog
                try:
                    _rootlog.error(
                        "neo4j.merge_rel.error",
                        extra={
                            "event": "neo4j.merge_rel.error",
                            "entity": "graph",
                            "verb": "merge_rel",
                            "status": "error",
                            "src": src_id,
                            "dst": dst_id,
                            "rel": rel_type,
                            "reason": str(e),
                        },
                        exc_info=True,
                    )
                except Exception:
                    pass
            except Exception:
                pass
            if self._cb_fail_count >= max(1, self._cb_failure_threshold):
                self._cb_open_until = _t.time() + max(1, self._cb_cooldown_s)
        return None

    @staticmethod
    def _label_from_props(kind: Optional[str], modality: Optional[str]) -> str:
        """Pure helper for tests: decide label name from kind/modality."""
        k = (kind or "").strip().lower()
        m = (modality or "").strip().lower()
        if k == "episodic":
            return "Episodic"
        if k == "semantic":
            if m == "image":
                return "Image"
            if m == "audio":
                return "Voice"
            if m == "structured":
                return "Structured"
            return "Semantic"
        return "Node"

    async def repair_node_labels(self) -> Dict[str, int]:
        """修复节点标签缺失问题：确保所有Entity节点都有正确的类型标签

        Returns:
            修复统计：每个标签类型的修复数量
        """
        if not self._driver:
            return {}
        stats = {"Episodic": 0, "Image": 0, "Voice": 0, "Semantic": 0, "Structured": 0, "Node": 0}
        try:
            with self._driver.session() as sess:
                # 查询所有只有Entity标签但缺少类型标签的节点
                nodes = sess.run("""
                    MATCH (n:Entity)
                    WHERE NOT n:Episodic
                      AND NOT n:Image
                      AND NOT n:Voice
                      AND NOT n:Semantic
                      AND NOT n:Structured
                      AND NOT n:Node
                    RETURN n.id as id, n.kind as kind, n.modality as modality
                """)
                for node in nodes:
                    nid = node["id"]
                    kind = node["kind"]
                    modality = node["modality"]
                    label = self._label_from_props(kind, modality)
                    # 添加对应的类型标签
                    sess.run(
                        f"MATCH (n:Entity {{id: $id}}) SET n:{label}",
                        id=nid
                    )
                    if label in stats:
                        stats[label] += 1
                    else:
                        stats["Node"] += 1
        except Exception:
            pass
        return stats

    # ---- Equivalence pending workflow helpers ----
    async def add_pending_equivalence(self, src_id: str, dst_id: str, *, score: Optional[float] = None, reason: Optional[str] = None) -> None:
        """Create or mark an equivalence relation as pending between two nodes.

        Implementation: MERGE (s)-[r:EQUIVALENCE]->(d) SET r.pending=true, r.score=?, r.reason=?, r.updated_at=timestamp()
        """
        if not self._driver:
            return None
        try:
            with self._driver.session() as sess:
                sess.run(
                    "MERGE (s:Entity {id:$src}) MERGE (d:Entity {id:$dst}) "
                    "MERGE (s)-[r:EQUIVALENCE]->(d) SET r.pending=true, r.score = $score, r.reason = $reason, r.updated_at = timestamp()",
                    src=src_id,
                    dst=dst_id,
                    score=(float(score) if score is not None else None),
                    reason=(str(reason) if reason is not None else None),
                )
        except Exception:
            pass

    async def list_pending_equivalence(self, *, limit: int = 50) -> dict:
        if not self._driver:
            return {"pending": []}
        try:
            with self._driver.session() as sess:
                q = (
                    "MATCH (s:Entity)-[r:EQUIVALENCE]->(d:Entity) "
                    "WHERE coalesce(r.pending,false) = true "
                    "RETURN s.id AS src, d.id AS dst, coalesce(r.score,0.0) AS score, r.reason AS reason "
                    "LIMIT $lim"
                )
                rows = sess.run(q, lim=int(max(1, limit)))
                out = [{"src_id": rec["src"], "dst_id": rec["dst"], "score": float(rec.get("score", 0.0) or 0.0), "reason": rec.get("reason")} for rec in rows]
                return {"pending": out}
        except Exception:
            return {"pending": []}

    async def confirm_equivalence(self, pairs: list[tuple[str, str]], *, weight: float | None = None) -> int:
        """Confirm pending equivalence edges by clearing pending and setting confirmed_at.

        Returns number of edges affected.
        """
        if not self._driver or not pairs:
            return 0
        updated = 0
        try:
            with self._driver.session() as sess:
                for (src, dst) in pairs:
                    w = float(weight) if weight is not None else None
                    # Ensure relation exists, then clear pending and set timestamps/weights
                    sess.run(
                        "MERGE (s:Entity {id:$src}) MERGE (d:Entity {id:$dst}) "
                        "MERGE (s)-[r:EQUIVALENCE]->(d) "
                        "SET r.pending = false, r.confirmed_at = timestamp(), r.weight = coalesce(r.weight, 0.0) + coalesce($w, 0.0)",
                        src=src, dst=dst, w=w,
                    )
                    updated += 1
        except Exception:
            pass
        return updated

    async def delete_equivalence(self, pairs: list[tuple[str, str]]) -> int:
        """Delete equivalence relations for the given pairs (pending or confirmed)."""
        if not self._driver or not pairs:
            return 0
        deleted = 0
        try:
            with self._driver.session() as sess:
                for (src, dst) in pairs:
                    sess.run(
                        "MATCH (s:Entity {id:$src})-[r:EQUIVALENCE]->(d:Entity {id:$dst}) DELETE r",
                        src=src, dst=dst,
                    )
                    deleted += 1
        except Exception:
            pass
        return deleted

    async def health(self) -> Dict[str, Any]:
        if not self._driver:
            return {"status": "unconfigured"}
        try:
            from neo4j.exceptions import AuthError, ServiceUnavailable
            with self._driver.session(database=self._database) as sess:
                res = sess.run("RETURN 1 AS ok").single()
                return {"status": "ok" if res and res.get("ok") == 1 else "unknown"}
        except AuthError:
            return {"status": "auth_error", "message": "Authentication failed. Check NEO4J_USER and NEO4J_PASSWORD in your .env file."}
        except ServiceUnavailable:
            return {"status": "unavailable", "message": "Cannot connect to Neo4j. Check if the service is running and the NEO4J_URI is correct."}
        except Exception as e:
            return {"status": "unknown", "error": str(e)}

    async def expand_neighbors(
        self,
        seed_ids: List[str],
        *,
        rel_whitelist: Optional[List[str]] = None,
        max_hops: int = 1,
        neighbor_cap_per_seed: int = 5,
        user_ids: Optional[List[str]] = None,
        memory_domain: Optional[str] = None,
        memory_scope: Optional[str] = None,
        restrict_to_user: bool = True,
        restrict_to_domain: bool = True,
        restrict_to_scope: bool = True,
    ) -> Dict[str, Any]:
        import time as _t
        if self._cb_open_until and _t.time() < self._cb_open_until:
            return {"neighbors": {}, "edges": []}
        if not self._driver:
            return {"neighbors": {}, "edges": []}
        rels = rel_whitelist or []
        result: Dict[str, Any] = {"neighbors": {}, "edges": []}
        try:
            with self._driver.session() as sess:
                for sid in seed_ids:
                    if max_hops <= 0:
                        result["neighbors"][sid] = []
                        continue
                    nbrs_map: Dict[str, Dict[str, Any]] = {}
                    # hop=1
                    where_parts = []
                    params = {"sid": sid}
                    if rels:
                        where_parts.append("type(r) IN $rels")
                        params["rels"] = rels
                    if restrict_to_user and user_ids:
                        where_parts.append("ANY(u IN n.user_id WHERE u IN $uids)")
                        params["uids"] = user_ids
                    if restrict_to_domain and memory_domain is not None:
                        where_parts.append("n.memory_domain = $domain")
                        params["domain"] = memory_domain
                    if restrict_to_scope and memory_scope is not None:
                        where_parts.append("n.memory_scope = $mscope")
                        params["mscope"] = memory_scope
                    where_clause = (" WHERE " + " AND ".join(where_parts)) if where_parts else ""
                    q1 = (
                        f"MATCH (s {{id:$sid}})-[r]->(n){where_clause} "
                        "RETURN n.id AS nid, type(r) AS rel, coalesce(r.weight,0.0) AS w"
                    )
                    recs1 = sess.run(q1, **params)
                    for rec in recs1:
                        nid = rec["nid"]
                        w = float(rec["w"] or 0.0)
                        # keep strongest edge and minimal hop
                        if nid not in nbrs_map or w > float(nbrs_map[nid].get("weight", 0.0)):
                            nbrs_map[nid] = {"to": nid, "rel": rec["rel"], "weight": w, "hop": 1}
                        else:
                            try:
                                prev_hop = int(nbrs_map[nid].get("hop", 1))
                                nbrs_map[nid]["hop"] = min(prev_hop, 1)
                            except Exception:
                                nbrs_map[nid]["hop"] = 1
                    # hop=2 (only if requested)
                    if max_hops >= 2:
                        params2 = {"sid": sid}
                        where_parts2 = []
                        if rels:
                            where_parts2.append("type(r1) IN $rels AND type(r2) IN $rels")
                            params2["rels"] = rels
                        if restrict_to_user and user_ids:
                            where_parts2.append("ANY(u IN n.user_id WHERE u IN $uids)")
                            params2["uids"] = user_ids
                        if restrict_to_domain and memory_domain is not None:
                            where_parts2.append("n.memory_domain = $domain")
                            params2["domain"] = memory_domain
                        if restrict_to_scope and memory_scope is not None:
                            where_parts2.append("n.memory_scope = $mscope")
                            params2["mscope"] = memory_scope
                        where_clause2 = (" WHERE " + " AND ".join(where_parts2)) if where_parts2 else ""
                        q2 = (
                            f"MATCH (s {{id:$sid}})-[r1]->(m)-[r2]->(n){where_clause2} "
                            "RETURN n.id AS nid, type(r2) AS rel, coalesce(r2.weight,0.0) AS w"
                        )
                        recs2 = sess.run(q2, **params2)
                        for rec in recs2:
                            nid = rec["nid"]
                            w = float(rec["w"] or 0.0)
                            if nid == sid:
                                continue
                            if nid not in nbrs_map or w > float(nbrs_map[nid].get("weight", 0.0)):
                                nbrs_map[nid] = {"to": nid, "rel": rec["rel"], "weight": w, "hop": 2}
                            else:
                                try:
                                    prev_hop = int(nbrs_map[nid].get("hop", 2))
                                    nbrs_map[nid]["hop"] = min(prev_hop, 2)
                                except Exception:
                                    nbrs_map[nid]["hop"] = 2
                    # finalize per sid
                    lst = sorted(nbrs_map.values(), key=lambda x: x["weight"], reverse=True)[:neighbor_cap_per_seed]
                    result["neighbors"][sid] = lst
            self._cb_fail_count = 0
            return result
        except Exception:
            self._cb_fail_count += 1
            if self._cb_fail_count >= max(1, self._cb_failure_threshold):
                self._cb_open_until = _t.time() + max(1, self._cb_cooldown_s)
            return {"neighbors": {}, "edges": []}

    # Optional placeholders to align with MemoryService usage
    async def delete_node(self, node_id: str) -> None:
        return None

    # Decay relation weights by factor (0..1)
    async def decay_edges(self, *, factor: float = 0.9, rel_whitelist: Optional[List[str]] = None, min_weight: float = 0.0) -> None:
        if not self._driver:
            return None
        try:
            with self._driver.session() as sess:
                if rel_whitelist:
                    sess.run(
                        "MATCH ()-[r]->() WHERE type(r) IN $rels AND coalesce(r.weight,0.0) > $min SET r.weight = r.weight * $f",
                        rels=rel_whitelist, f=float(factor), min=float(min_weight),
                    )
                else:
                    sess.run(
                        "MATCH ()-[r]->() WHERE coalesce(r.weight,0.0) > $min SET r.weight = r.weight * $f",
                        f=float(factor), min=float(min_weight),
                    )
        except Exception:
            pass

    # ---- Enhanced: transactional helpers, batch MERGE and path queries ----

    def _write_with_retry(self, fn: Callable[[Any], Any]) -> None:
        import time as _t
        from modules.memory.application.metrics import inc as _inc, add_tx_latency_ms as _addtx  # type: ignore
        if not self._driver:
            return None
        attempts = 3
        backoff = 0.1
        for i in range(attempts):
            try:
                t0 = _t.perf_counter()
                with self._driver.session() as sess:
                    res = sess.execute_write(lambda tx: fn(tx))
                _addtx(int((_t.perf_counter() - t0) * 1000))
                if i > 0:
                    try:
                        _inc("neo4j_tx_retries_total", i)
                    except Exception:
                        pass
                return res
            except Exception:
                self._cb_fail_count += 1
                if i == attempts - 1:
                    # open breaker
                    self._cb_open_until = _t.time() + max(1, self._cb_cooldown_s)
                    try:
                        _inc("neo4j_tx_failures_total", 1)
                    except Exception:
                        pass
                    raise
                _t.sleep(backoff)
                backoff = min(backoff * 2, 1.6)

    def _read_with_retry(self, fn: Callable[[Any], Any]):
        import time as _t
        from modules.memory.application.metrics import add_tx_latency_ms as _addtx, inc as _inc  # type: ignore
        if not self._driver:
            return None
        attempts = 3
        backoff = 0.1
        for i in range(attempts):
            try:
                t0 = _t.perf_counter()
                with self._driver.session() as sess:
                    res = sess.execute_read(lambda tx: fn(tx))
                _addtx(int((_t.perf_counter() - t0) * 1000))
                if i > 0:
                    try:
                        _inc("neo4j_tx_retries_total", i)
                    except Exception:
                        pass
                return res
            except Exception:
                if i == attempts - 1:
                    # open breaker
                    self._cb_open_until = _t.time() + max(1, self._cb_cooldown_s)
                    try:
                        _inc("neo4j_tx_failures_total", 1)
                    except Exception:
                        pass
                    raise
                _t.sleep(backoff)
                backoff = min(backoff * 2, 1.6)

    async def merge_nodes_edges_batch(self, entries: List[MemoryEntry], edges: Optional[List[Edge]] = None, *, chunk_size: int = 500) -> None:
        if not self._driver or not entries and not edges:
            return None
        # batch nodes
        nodes_payload: List[Dict[str, Any]] = []
        for e in entries or []:
            if not e.id:
                continue
            md = dict(e.metadata)
            nodes_payload.append({
                "id": e.id,
                "kind": e.kind,
                "modality": e.modality,
                "text": (e.contents[0] if e.contents else None),
                "source": md.get("source"),
                "ts": md.get("timestamp"),
                "clip": md.get("clip_id"),
                "domain": md.get("memory_domain"),
                "run": md.get("run_id"),
                "uids": md.get("user_id"),
                "scope": md.get("memory_scope"),
            })
        def _merge_nodes(tx, chunk: List[Dict[str, Any]]):
            cypher = (
                "UNWIND $nodes AS n "
                "MERGE (e:Entity {id:n.id}) "
                "SET e.kind=n.kind, e.modality=n.modality, e.text=n.text, e.source=n.source, "
                "e.timestamp=n.ts, e.clip_id=n.clip, e.memory_domain=n.domain, e.run_id=n.run, e.user_id=n.uids, e.memory_scope=n.scope "
                # label backfill for each node
                "FOREACH (_ IN CASE WHEN n.kind = 'episodic' THEN [1] ELSE [] END | SET e:Episodic) "
                "FOREACH (_ IN CASE WHEN n.kind = 'semantic' AND n.modality = 'image' THEN [1] ELSE [] END | SET e:Image) "
                "FOREACH (_ IN CASE WHEN n.kind = 'semantic' AND n.modality = 'audio' THEN [1] ELSE [] END | SET e:Voice) "
                "FOREACH (_ IN CASE WHEN n.kind = 'semantic' AND n.modality = 'structured' THEN [1] ELSE [] END | SET e:Structured) "
                "FOREACH (_ IN CASE WHEN n.kind = 'semantic' AND NOT n.modality IN ['image','audio','structured'] THEN [1] ELSE [] END | SET e:Semantic) "
            )
            tx.run(cypher, nodes=chunk)
        for i in range(0, len(nodes_payload), max(1, int(chunk_size))):
            chunk = nodes_payload[i:i+chunk_size]
            if not chunk:
                continue
            self._write_with_retry(lambda tx, c=chunk: _merge_nodes(tx, c))
            try:
                from modules.memory.application.metrics import inc as _inc  # type: ignore
                _inc("neo4j_batch_nodes_total", len(chunk))
            except Exception:
                pass

        # batch relations
        rels_payload: List[Dict[str, Any]] = []
        for r in edges or []:
            rels_payload.append({"src": r.src_id, "dst": r.dst_id, "rel": r.rel_type, "weight": float(r.weight if r.weight is not None else 1.0)})
        def _merge_rels(tx, chunk: List[Dict[str, Any]]):
            # NOTE: Neo4j 不支持参数化关系类型，使用 CASE/FOREACH 或 APOC 更灵活；这里用简单分支处理常见关系
            # 为简化，这里统一用字符串 rel 存储类型，MERGE 通过 apoc（若不可用，退化为单类型 prefer），实际生产建议按类型拆批
            # 简化实现：动态构造语句（小批次内安全）
            # 安全加固：添加关系类型白名单验证，防止Cypher注入
            ALLOWED_RELS = {
                # 基础关系
                "APPEARS_IN", "SAID_BY", "DESCRIBES", "REFERENCES", "PART_OF",
                "RELATED_TO", "SIMILAR_TO", "BEFORE", "AFTER", "EQUIVALENCE",
                # 项目扩展关系
                "TEMPORAL_NEXT",  # 时序链
                "CO_OCCURS",      # 共现
                "LOCATED_IN",     # 位置
                "EXECUTED",       # 设备执行
                "PREFER",         # 偏好/权重偏置
                "OCCURS_AT",      # 事件发生于时间节点
            }
            for r in chunk:
                rel = str(r.get("rel", "REL")).upper()
                # 安全检查：仅允许白名单中的关系类型
                if rel not in ALLOWED_RELS:
                    raise ValueError(f"Invalid relation type: {rel}. Must be one of {ALLOWED_RELS}")

                cypher = (
                    f"MERGE (s:Entity {{id:$src}}) MERGE (d:Entity {{id:$dst}}) "
                    f"MERGE (s)-[e:{rel}]->(d) SET e.weight = coalesce(e.weight,0.0) + $w"
                )
                tx.run(cypher, src=r["src"], dst=r["dst"], w=r["weight"])
        for i in range(0, len(rels_payload), max(1, int(chunk_size))):
            chunk = rels_payload[i:i+chunk_size]
            if not chunk:
                continue
            self._write_with_retry(lambda tx, c=chunk: _merge_rels(tx, c))
            try:
                from modules.memory.application.metrics import inc as _inc  # type: ignore
                _inc("neo4j_batch_rels_total", len(chunk))
            except Exception:
                pass

    async def merge_rel_batch(self, links: List[Tuple[str, str, str, float]], *, chunk_size: int = 1000) -> None:
        # links: list of (src, dst, rel_type, weight)
        payload = [{"src": a, "dst": b, "rel": r, "weight": float(w)} for (a, b, r, w) in links]
        await self.merge_nodes_edges_batch([], [Edge(src_id=p["src"], dst_id=p["dst"], rel_type=p["rel"], weight=p["weight"]) for p in payload], chunk_size=chunk_size)

    async def find_paths(self, seed_ids: List[str], *, rel_whitelist: Optional[List[str]] = None, max_hops: int = 1, min_weight: float = 0.0, user_ids: Optional[List[str]] = None, memory_domain: Optional[str] = None, cap: int = 1000) -> Dict[str, List[Dict[str, Any]]]:
        """Find neighbors up to max_hops with attribute filters.

        Returns {seed_id: [{to, rel, weight, hop}...]}
        """
        if not self._driver:
            return {"neighbors": {}}
        rels = list(rel_whitelist or [])
        def _read(tx):
            out: Dict[str, List[Dict[str, Any]]] = {}
            for sid in seed_ids:
                items: List[Dict[str, Any]] = []
                # hop1
                where_parts = ["coalesce(r.weight,0.0) >= $minw"]
                params = {"sid": sid, "minw": float(min_weight)}
                if rels:
                    where_parts.append("type(r) IN $rels")
                    params["rels"] = rels
                if user_ids:
                    where_parts.append("($uids IS NULL OR ANY(u IN n.user_id WHERE u IN $uids))")
                    params["uids"] = user_ids
                if memory_domain is not None:
                    where_parts.append("($domain IS NULL OR n.memory_domain = $domain)")
                    params["domain"] = memory_domain
                wc = " AND ".join(where_parts)
                q1 = f"MATCH (s:Entity {{id:$sid}})-[r]->(n) WHERE {wc} RETURN n.id AS nid, type(r) AS rel, r.weight AS w LIMIT $cap"
                params["cap"] = int(cap)
                for rec in tx.run(q1, **params):
                    items.append({"to": rec["nid"], "rel": rec["rel"], "weight": float(rec["w"] or 0.0), "hop": 1})
                # hop2 optional
                if max_hops >= 2:
                    q2 = f"MATCH (s:Entity {{id:$sid}})-[r1]->(m)-[r2]->(n) WHERE {' AND '.join(where_parts).replace('r','r2')} RETURN n.id AS nid, type(r2) AS rel, r2.weight AS w LIMIT $cap"
                    for rec in tx.run(q2, **params):
                        items.append({"to": rec["nid"], "rel": rec["rel"], "weight": float(rec["w"] or 0.0), "hop": 2})
                out[sid] = items[:cap]
            return out
        res = self._read_with_retry(_read)
        return {"neighbors": res or {}}
