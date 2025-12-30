#!/usr/bin/env python3
"""TKG Data Cleanup Script.

This script cleans up duplicate Entity(PERSON) nodes and prepares the database
for unified TKG memory model.

Usage:
    # Dry run (preview changes)
    uv run python scripts/cleanup_tkg_data.py --dry-run
    
    # Execute cleanup
    uv run python scripts/cleanup_tkg_data.py
    
    # Also clear identity registry
    uv run python scripts/cleanup_tkg_data.py --clear-identity-registry
"""

import argparse
import os
import sys
from typing import Dict, List, Tuple

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_neo4j_driver():
    """Get Neo4j driver from environment."""
    from neo4j import GraphDatabase
    
    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USER", "neo4j")
    password = os.getenv("NEO4J_PASSWORD", "password")
    
    return GraphDatabase.driver(uri, auth=(user, password))


def analyze_duplicate_entities(driver, dry_run: bool = True) -> Dict[str, List[str]]:
    """Find duplicate Entity(PERSON) nodes by cluster_label.
    
    Returns:
        Dict mapping cluster_label -> list of entity IDs (first is kept, rest are duplicates)
    """
    with driver.session() as session:
        result = session.run("""
            MATCH (e:Entity)
            WHERE e.type = 'PERSON' AND e.cluster_label IS NOT NULL
            WITH e.cluster_label AS cluster, collect(e.id) AS ids, count(*) AS cnt
            WHERE cnt > 1
            RETURN cluster, ids, cnt
            ORDER BY cnt DESC
        """)
        
        duplicates = {}
        for record in result:
            cluster = record["cluster"]
            ids = record["ids"]
            cnt = record["cnt"]
            duplicates[cluster] = ids
            print(f"  Cluster '{cluster}': {cnt} entities -> keep {ids[0]}, remove {ids[1:]}")
        
        return duplicates


def delete_duplicate_entities(driver, duplicates: Dict[str, List[str]], dry_run: bool = True) -> int:
    """Delete duplicate Entity nodes, keeping the first one per cluster."""
    total_deleted = 0
    
    for cluster, ids in duplicates.items():
        if len(ids) <= 1:
            continue
        
        # IDs to delete (keep first)
        to_delete = ids[1:]
        
        if dry_run:
            print(f"  [DRY RUN] Would delete {len(to_delete)} entities for cluster '{cluster}'")
            total_deleted += len(to_delete)
        else:
            with driver.session() as session:
                result = session.run("""
                    MATCH (e:Entity)
                    WHERE e.id IN $ids
                    DETACH DELETE e
                    RETURN count(e) AS deleted
                """, ids=to_delete)
                deleted = result.single()["deleted"]
                total_deleted += deleted
                print(f"  Deleted {deleted} entities for cluster '{cluster}'")
    
    return total_deleted


def count_orphaned_person_entities(driver) -> Tuple[int, List[str]]:
    """Find Entity(PERSON) nodes with no relationships."""
    with driver.session() as session:
        result = session.run("""
            MATCH (e:Entity)
            WHERE e.type = 'PERSON'
              AND NOT (e)--()
            RETURN e.id AS id
            LIMIT 100
        """)
        orphans = [record["id"] for record in result]
        
        # Count total
        count_result = session.run("""
            MATCH (e:Entity)
            WHERE e.type = 'PERSON'
              AND NOT (e)--()
            RETURN count(e) AS cnt
        """)
        total = count_result.single()["cnt"]
        
        return total, orphans


def delete_orphaned_entities(driver, dry_run: bool = True) -> int:
    """Delete Entity(PERSON) nodes with no relationships."""
    if dry_run:
        total, orphans = count_orphaned_person_entities(driver)
        print(f"  [DRY RUN] Would delete {total} orphaned PERSON entities")
        for oid in orphans[:10]:
            print(f"    - {oid}")
        if total > 10:
            print(f"    ... and {total - 10} more")
        return total
    
    with driver.session() as session:
        result = session.run("""
            MATCH (e:Entity)
            WHERE e.type = 'PERSON'
              AND NOT (e)--()
            DELETE e
            RETURN count(e) AS deleted
        """)
        deleted = result.single()["deleted"]
        print(f"  Deleted {deleted} orphaned PERSON entities")
        return deleted


def clear_identity_registry(db_path: str, dry_run: bool = True) -> int:
    """Clear the SQLite identity registry."""
    import sqlite3
    
    if not os.path.exists(db_path):
        print(f"  Identity registry not found: {db_path}")
        return 0
    
    conn = sqlite3.connect(db_path)
    cursor = conn.cursor()
    
    # Count records
    cursor.execute("SELECT COUNT(*) FROM person_prototypes")
    count = cursor.fetchone()[0]
    
    if dry_run:
        print(f"  [DRY RUN] Would delete {count} person prototypes from {db_path}")
    else:
        cursor.execute("DELETE FROM person_prototypes")
        conn.commit()
        print(f"  Deleted {count} person prototypes from {db_path}")
    
    conn.close()
    return count


def show_entity_stats(driver):
    """Show current Entity statistics."""
    with driver.session() as session:
        result = session.run("""
            MATCH (e:Entity)
            RETURN e.type AS type, count(*) AS cnt
            ORDER BY cnt DESC
        """)
        
        print("  Entity Statistics:")
        for record in result:
            print(f"    {record['type']}: {record['cnt']}")
        
        # Check for duplicates
        dup_result = session.run("""
            MATCH (e:Entity)
            WHERE e.type = 'PERSON' AND e.cluster_label IS NOT NULL
            WITH e.cluster_label AS cluster, count(*) AS cnt
            WHERE cnt > 1
            RETURN sum(cnt - 1) AS total_duplicates, count(*) AS clusters_with_dups
        """)
        dup_record = dup_result.single()
        print(f"  Duplicate PERSON entities: {dup_record['total_duplicates'] or 0} across {dup_record['clusters_with_dups'] or 0} clusters")


def main():
    parser = argparse.ArgumentParser(description="TKG Data Cleanup Script")
    parser.add_argument("--dry-run", action="store_true", help="Preview changes without executing")
    parser.add_argument("--clear-identity-registry", action="store_true", help="Also clear SQLite identity registry")
    parser.add_argument("--identity-db", default=".cache/memorization/identity_registry.sqlite3", help="Path to identity registry DB")
    parser.add_argument("--skip-duplicates", action="store_true", help="Skip duplicate entity cleanup")
    parser.add_argument("--skip-orphans", action="store_true", help="Skip orphaned entity cleanup")
    args = parser.parse_args()
    
    print("=" * 60)
    print("TKG Data Cleanup Script")
    print("=" * 60)
    
    if args.dry_run:
        print("\n[DRY RUN MODE - No changes will be made]\n")
    
    # Load environment
    from dotenv import load_dotenv
    load_dotenv()
    
    driver = get_neo4j_driver()
    
    try:
        # Show current stats
        print("\n1. Current Entity Statistics")
        print("-" * 40)
        show_entity_stats(driver)
        
        total_deleted = 0
        
        # Cleanup duplicates
        if not args.skip_duplicates:
            print("\n2. Analyzing Duplicate Entities")
            print("-" * 40)
            duplicates = analyze_duplicate_entities(driver, args.dry_run)
            
            if duplicates:
                print(f"\nFound {len(duplicates)} clusters with duplicates")
                print("\n3. Deleting Duplicate Entities")
                print("-" * 40)
                deleted = delete_duplicate_entities(driver, duplicates, args.dry_run)
                total_deleted += deleted
            else:
                print("  No duplicates found!")
        
        # Cleanup orphans
        if not args.skip_orphans:
            print("\n4. Cleaning Orphaned Entities")
            print("-" * 40)
            deleted = delete_orphaned_entities(driver, args.dry_run)
            total_deleted += deleted
        
        # Clear identity registry
        if args.clear_identity_registry:
            print("\n5. Clearing Identity Registry")
            print("-" * 40)
            clear_identity_registry(args.identity_db, args.dry_run)
        
        # Final stats
        if not args.dry_run:
            print("\n6. Final Entity Statistics")
            print("-" * 40)
            show_entity_stats(driver)
        
        print("\n" + "=" * 60)
        if args.dry_run:
            print(f"DRY RUN COMPLETE: Would delete {total_deleted} entities")
            print("Run without --dry-run to execute cleanup")
        else:
            print(f"CLEANUP COMPLETE: Deleted {total_deleted} entities")
        print("=" * 60)
        
    finally:
        driver.close()


if __name__ == "__main__":
    main()

