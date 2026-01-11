#!/usr/bin/env python3
"""Reset session markers to allow re-processing with LLM extraction.

This script resets markers for sessions that were ingested without LLM (completed_no_llm)
or with the old buggy behavior (completed with empty facts).

By default, it resets BOTH 'completed' and 'completed_no_llm' markers.

Usage:
    # Preview what would be reset (default: both completed and completed_no_llm)
    uv run python scripts/reset_session_markers.py --session-prefix locomo --dry-run

    # Actually reset markers
    uv run python scripts/reset_session_markers.py --session-prefix locomo

    # Reset specific sessions
    uv run python scripts/reset_session_markers.py --sessions locomo_session_1 locomo_session_2

    # Reset only old buggy 'completed' markers (not completed_no_llm)
    uv run python scripts/reset_session_markers.py --session-prefix locomo --status completed
"""

from __future__ import annotations

import argparse
import os
import sys
from typing import Any, Dict, List, Optional

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def get_qdrant_client():
    """Get Qdrant client from environment/config."""
    try:
        from qdrant_client import QdrantClient
    except ImportError:
        print("Error: qdrant-client not installed. Run: pip install qdrant-client")
        sys.exit(1)

    host = os.getenv("QDRANT_HOST", "127.0.0.1")
    port = int(os.getenv("QDRANT_PORT", "6333"))
    api_key = os.getenv("QDRANT_API_KEY")

    return QdrantClient(host=host, port=port, api_key=api_key)


def find_markers(
    client,
    collection: str,
    session_prefix: Optional[str] = None,
    session_ids: Optional[List[str]] = None,
    tenant_id: Optional[str] = None,
) -> List[Dict[str, Any]]:
    """Find session markers in Qdrant."""
    from qdrant_client.models import Filter, FieldCondition, MatchValue

    must = [
        FieldCondition(key="metadata.node_type", match=MatchValue(value="session_marker")),
    ]

    if tenant_id:
        must.append(FieldCondition(key="metadata.tenant_id", match=MatchValue(value=tenant_id)))

    # Build filter
    scroll_filter = Filter(must=must)

    markers = []
    offset = None

    while True:
        results = client.scroll(
            collection_name=collection,
            scroll_filter=scroll_filter,
            limit=100,
            offset=offset,
            with_payload=True,
        )

        points, next_offset = results
        for point in points:
            payload = point.payload or {}
            metadata = payload.get("metadata", {})
            session_id = str(metadata.get("session_id") or "")
            status = str(metadata.get("status") or "")

            # Filter by session prefix or specific session IDs
            if session_prefix and not session_id.startswith(session_prefix):
                continue
            if session_ids and session_id not in session_ids:
                continue

            markers.append({
                "id": point.id,
                "session_id": session_id,
                "status": status,
                "tenant_id": str(metadata.get("tenant_id") or ""),
                "fact_ids": metadata.get("fact_ids", []),
                "event_ids": metadata.get("event_ids", []),
            })

        if next_offset is None:
            break
        offset = next_offset

    return markers


def delete_markers(client, collection: str, marker_ids: List[str], dry_run: bool = True) -> int:
    """Delete markers by ID."""
    if not marker_ids:
        return 0

    if dry_run:
        print(f"  [DRY-RUN] Would delete {len(marker_ids)} markers")
        return len(marker_ids)

    from qdrant_client.models import PointIdsList

    client.delete(
        collection_name=collection,
        points_selector=PointIdsList(points=marker_ids),
    )
    print(f"  Deleted {len(marker_ids)} markers")
    return len(marker_ids)


def main():
    parser = argparse.ArgumentParser(description="Reset session markers for re-processing")
    parser.add_argument("--collection", default="memory_text", help="Qdrant collection name")
    parser.add_argument("--session-prefix", help="Filter by session ID prefix (e.g., 'locomo')")
    parser.add_argument("--sessions", nargs="+", help="Specific session IDs to reset")
    parser.add_argument("--tenant-id", help="Filter by tenant ID")
    parser.add_argument(
        "--status",
        nargs="+",
        default=["completed", "completed_no_llm"],
        help="Reset markers with these statuses (default: completed completed_no_llm)"
    )
    parser.add_argument("--dry-run", action="store_true", help="Preview without making changes")
    args = parser.parse_args()

    if not args.session_prefix and not args.sessions:
        print("Error: Must specify either --session-prefix or --sessions")
        sys.exit(1)

    print("=" * 60)
    print("Session Marker Reset Script")
    print("=" * 60)

    if args.dry_run:
        print("\n[DRY RUN MODE - No changes will be made]\n")

    client = get_qdrant_client()

    print(f"\nSearching for markers in collection '{args.collection}'...")
    if args.session_prefix:
        print(f"  Session prefix: {args.session_prefix}")
    if args.sessions:
        print(f"  Sessions: {args.sessions}")
    if args.tenant_id:
        print(f"  Tenant ID: {args.tenant_id}")
    print(f"  Status filter: {args.status}")

    markers = find_markers(
        client,
        collection=args.collection,
        session_prefix=args.session_prefix,
        session_ids=args.sessions,
        tenant_id=args.tenant_id,
    )

    print(f"\nFound {len(markers)} markers:")
    for m in markers[:10]:
        print(f"  - {m['session_id']}: status={m['status']}, facts={len(m['fact_ids'])}, events={len(m['event_ids'])}")
    if len(markers) > 10:
        print(f"  ... and {len(markers) - 10} more")

    # Filter by status (args.status is a list)
    status_set = set(args.status)
    to_reset = [m for m in markers if m["status"] in status_set]
    print(f"\nMarkers with status in {args.status}: {len(to_reset)}")

    if not to_reset:
        print("\nNo markers to reset.")
        return 0

    # Confirm
    if not args.dry_run:
        response = input(f"\nDelete {len(to_reset)} markers? (y/N): ")
        if response.lower() != "y":
            print("Aborted.")
            return 1

    # Delete
    marker_ids = [m["id"] for m in to_reset]
    deleted = delete_markers(client, args.collection, marker_ids, dry_run=args.dry_run)

    print("\n" + "=" * 60)
    if args.dry_run:
        print(f"DRY RUN COMPLETE: Would delete {deleted} markers")
        print("Run without --dry-run to execute.")
    else:
        print(f"COMPLETE: Deleted {deleted} markers")
        print("Sessions can now be re-ingested with proper LLM extraction.")
    print("=" * 60)

    return 0


if __name__ == "__main__":
    sys.exit(main())
