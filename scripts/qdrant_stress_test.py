import asyncio
import time
import numpy as np
import uuid
import os
from qdrant_client import AsyncQdrantClient
from qdrant_client.models import VectorParams, Distance, PointStruct
from dataclasses import dataclass

# Configuration
QDRANT_HOST = os.getenv("QDRANT_HOST", "127.0.0.1")
QDRANT_PORT = int(os.getenv("QDRANT_PORT", 6333))
COLLECTION_NAME = "stress_test_collection"
VECTOR_DIM = 1536
TOTAL_POINTS_PER_ROUND = 2000 # Total points to write per concurrency level to get average
BATCH_SIZE = 64 # Typical batch size for vector DBs

@dataclass
class RoundStats:
    concurrency: int
    tps: float
    avg_latency: float
    error_count: int

async def init_collection(client: AsyncQdrantClient):
    # Check if exists and delete
    if await client.collection_exists(COLLECTION_NAME):
        await client.delete_collection(COLLECTION_NAME)
    
    # Create new optimized for write speed test
    await client.create_collection(
        collection_name=COLLECTION_NAME,
        vectors_config=VectorParams(size=VECTOR_DIM, distance=Distance.COSINE),
        optimizers_config=None, # Use default
    )
    print(f"✅ Created clean collection '{COLLECTION_NAME}'")

async def write_batch(client: AsyncQdrantClient, batch_size: int) -> float:
    # Generate random data locally (CPU bound, but fast enough compared to IO)
    vectors = np.random.rand(batch_size, VECTOR_DIM).astype(np.float32).tolist()
    points = [
        PointStruct(id=str(uuid.uuid4()), vector=v, payload={"test": "data"}) 
        for v in vectors
    ]
    
    start = time.time()
    try:
        await client.upsert(
            collection_name=COLLECTION_NAME,
            points=points,
            wait=False # Async write, crucial for high throughput!
        )
        return time.time() - start
    except Exception as e:
        print(f"❌ Write error: {e}")
        return -1.0

async def stress_round(client: AsyncQdrantClient, concurrency: int) -> RoundStats:
    print(f"\n🚀 Testing Concurrency: {concurrency}")
    
    # Number of batches needed to reach roughly TOTAL_POINTS_PER_ROUND
    # Ensure total tasks is multiple of concurrency for fair distribution
    total_batches = max(concurrency, TOTAL_POINTS_PER_ROUND // BATCH_SIZE)
    # Align to concurrency
    total_batches = (total_batches // concurrency) * concurrency 
    if total_batches == 0: total_batches = concurrency

    print(f"   Target: {total_batches * BATCH_SIZE} points ({total_batches} batches)")

    tasks = []
    # Create all tasks
    for _ in range(total_batches):
        tasks.append(write_batch(client, BATCH_SIZE))
    
    # Run with semaphore to control concurrency
    sem = asyncio.Semaphore(concurrency)
    
    async def limited_task():
        async with sem:
            return await write_batch(client, BATCH_SIZE)

    start_time = time.time()
    # Re-create tasks with semaphore logic
    real_tasks = [limited_task() for _ in range(total_batches)]
    results = await asyncio.gather(*real_tasks)
    total_time = time.time() - start_time
    
    # Stats
    valid_latencies = [t for t in results if t >= 0]
    error_count = len(results) - len(valid_latencies)
    avg_latency = sum(valid_latencies) / len(valid_latencies) if valid_latencies else 0
    total_points = len(valid_latencies) * BATCH_SIZE
    tps = total_points / total_time if total_time > 0 else 0

    return RoundStats(concurrency, tps, avg_latency, error_count)

async def main():
    print(f"===================================================")
    print(f"   Qdrant Local Stress Test Tool")
    print(f"   Target: {QDRANT_HOST}:{QDRANT_PORT}")
    print(f"   Dim: {VECTOR_DIM} | Batch: {BATCH_SIZE}")
    print(f"===================================================")

    # Unset proxy env vars to prevent httpx from trying to use SOCKS/HTTP proxies for localhost
    # This avoids the "socksio not installed" error and ensures direct connection
    os.environ.pop("HTTP_PROXY", None)
    os.environ.pop("HTTPS_PROXY", None)
    os.environ.pop("ALL_PROXY", None)
    os.environ["NO_PROXY"] = "*" # Aggressively force no proxy

    client = AsyncQdrantClient(host=QDRANT_HOST, port=QDRANT_PORT)
    
    # Setup
    try:
        await init_collection(client)
        
        # Concurrency Levels to Test
        levels = [10, 30, 50, 100, 200]
        
        print(f"\n{'Concurrency':<12} | {'TPS (Points/s)':<16} | {'Avg Latency':<12} | {'Errors':<6}")
        print("-" * 60)

        for level in levels:
            # Short warmup/cool down
            await asyncio.sleep(0.5)
            
            stats = await stress_round(client, level)
            print(f"{stats.concurrency:<12} | {stats.tps:<16.1f} | {stats.avg_latency*1000:<8.1f} ms | {stats.error_count:<6}")
            
            if stats.error_count > 0:
                print("   ⚠️  Errors detected. Stopping.")
                break

    finally:
        # Cleanup
        print("\n🧹 Cleaning up...")
        await client.delete_collection(COLLECTION_NAME)
        await client.close()

if __name__ == "__main__":
    asyncio.run(main())
