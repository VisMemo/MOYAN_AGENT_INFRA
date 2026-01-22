from __future__ import annotations

import argparse
import asyncio
import os
import uuid

from pymilvus import utility

from modules.memory.contracts.memory_models import MemoryEntry
from modules.memory.infra.milvus_store import MilvusStore


async def _run(host: str, port: int, keep: bool) -> int:
    suffix = uuid.uuid4().hex[:8]
    collection = f"memory_text_milvus_smoke_{suffix}"
    store = MilvusStore(
        {
            "host": host,
            "port": port,
            "collections": {"text": collection},
            "embedding": {"dim": 4},
        }
    )
    await store.ensure_collections()

    entry = MemoryEntry(
        id="milvus_smoke_1",
        kind="episodic",
        modality="text",
        contents=["hello milvus"],
        vectors={"text": [0.1, 0.2, 0.3, 0.4]},
        metadata={"tenant_id": "t1", "user_id": ["u1"], "memory_domain": "test"},
    )
    await store.upsert_vectors([entry])

    hits = await store.search_vectors(
        "hello milvus",
        {"tenant_id": "t1", "user_id": ["u1"], "memory_domain": "test"},
        topk=3,
    )
    print("hits:", len(hits))

    got = await store.get("milvus_smoke_1")
    print("get:", bool(got))

    await store.delete_ids(["milvus_smoke_1"])
    if not keep:
        utility.drop_collection(collection, using=store._alias)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--host", default=os.getenv("MILVUS_HOST", ""), help="Milvus host")
    parser.add_argument("--port", type=int, default=int(os.getenv("MILVUS_PORT", "0") or 0), help="Milvus port")
    parser.add_argument("--keep", action="store_true", help="Keep the test collection")
    args = parser.parse_args()

    host = str(args.host or "").strip()
    port = int(args.port or 0)
    if not host or port <= 0:
        raise SystemExit("MILVUS_HOST/MILVUS_PORT required or pass --host/--port")
    return asyncio.run(_run(host, port, args.keep))


if __name__ == "__main__":
    raise SystemExit(main())
