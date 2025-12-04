"""
检查 Neo4j 中 LoCoMo 导入后的图谱健康度，便于发现边/时间轴缺失问题。

示例：
  python benchmark/scripts/check_locomo_graph_health.py \
    --neo4j-uri bolt://localhost:7687 --user neo4j --password password \
    --tenant locomo_bench
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from typing import Dict

from neo4j import GraphDatabase


@dataclass
class Counts:
    entities: int
    events: int
    timeslices: int
    edges_participated: int
    edges_next: int
    edges_contains: int


def fetch_counts(session, tenant: str) -> Counts:
    def _scalar(query: str) -> int:
        rec = session.run(query, tenant=tenant).single()
        return rec.value() if rec else 0

    return Counts(
        entities=_scalar("MATCH (n:Entity {tenant_id:$tenant}) RETURN count(n)"),
        events=_scalar("MATCH (n:Event {tenant_id:$tenant}) RETURN count(n)"),
        timeslices=_scalar("MATCH (n:TimeSlice {tenant_id:$tenant}) RETURN count(n)"),
        edges_participated=_scalar(
            "MATCH (:Entity {tenant_id:$tenant})-[r:PARTICIPATED_IN]->(:Event {tenant_id:$tenant}) RETURN count(r)"
        ),
        edges_next=_scalar(
            "MATCH (:Event {tenant_id:$tenant})-[r:TEMPORAL_NEXT]->(:Event {tenant_id:$tenant}) RETURN count(r)"
        ),
        edges_contains=_scalar(
            "MATCH (:TimeSlice {tenant_id:$tenant})-[r:CONTAINS]->(:Event {tenant_id:$tenant}) RETURN count(r)"
        ),
    )


def sample_temporal_chain(session, tenant: str, limit: int = 3) -> Dict[str, int]:
    query = """
    MATCH (e:Event {tenant_id:$tenant})
    WITH e ORDER BY e.t_abs_start_unix ASC LIMIT $limit
    OPTIONAL MATCH (e)-[r:TEMPORAL_NEXT]->(n:Event {tenant_id:$tenant})
    RETURN e.id AS event_id, count(r) AS outgoing_next
    """
    res = session.run(query, tenant=tenant, limit=limit)
    return {rec["event_id"]: rec["outgoing_next"] for rec in res}


def main() -> None:
    parser = argparse.ArgumentParser(description="Check Neo4j graph health for LoCoMo import")
    parser.add_argument("--neo4j-uri", required=True)
    parser.add_argument("--user", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--tenant", default="locomo_bench")
    parser.add_argument("--database", default=None, help="可选，Neo4j database 名称")
    args = parser.parse_args()

    driver = GraphDatabase.driver(args.neo4j_uri, auth=(args.user, args.password))
    with driver.session(database=args.database) as session:
        counts = fetch_counts(session, args.tenant)
        chain = sample_temporal_chain(session, args.tenant)

    print("=== Graph Health (tenant: %s) ===" % args.tenant)
    print(f"Entities: {counts.entities}")
    print(f"Events: {counts.events}")
    print(f"TimeSlices: {counts.timeslices}")
    print(f"PARTICIPATED_IN edges: {counts.edges_participated}")
    print(f"TEMPORAL_NEXT edges: {counts.edges_next}")
    print(f"CONTAINS edges: {counts.edges_contains}")
    print("Sample TEMPORAL_NEXT fan-out (first few events):")
    for evt, deg in chain.items():
        print(f"  {evt}: {deg}")


if __name__ == "__main__":
    main()
