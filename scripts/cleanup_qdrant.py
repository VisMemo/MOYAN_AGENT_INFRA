#!/usr/bin/env python3
"""清空所有 Qdrant 集合"""

from qdrant_client import QdrantClient

client = QdrantClient(host="127.0.0.1", port=6333)

collections = client.get_collections()
print(f"Found {len(collections.collections)} collections")

for coll in collections.collections:
    print(f"Deleting collection: {coll.name}")
    try:
        client.delete_collection(coll.name)
        print(f"  ✓ Deleted {coll.name}")
    except Exception as e:
        print(f"  ✗ Failed to delete {coll.name}: {e}")

print("\n✓ Qdrant cleanup complete")
