#!/usr/bin/env python3
"""调试脚本：检查 Qdrant 中 tenant_work 的实际数据"""

from qdrant_client import QdrantClient

client = QdrantClient(host="127.0.0.1", port=6333)

# 查询 tenant_work 的所有数据
scroll_result = client.scroll(
    collection_name="memory_text",
    scroll_filter={
        "must": [
            {"key": "metadata.tenant_id", "match": {"value": "tenant_work"}}
        ]
    },
    limit=50,
    with_payload=True,
    with_vectors=False,
)

print(f"Found {len(scroll_result[0])} points for tenant_work\n")

for i, point in enumerate(scroll_result[0][:10], 1):
    payload = point.payload or {}
    meta = payload.get("metadata") or {}
    contents = payload.get("contents") or []
    
    print(f"[{i}] ID: {point.id}")
    print(f"    tenant_id: {meta.get('tenant_id')}")
    print(f"    user_id: {meta.get('user_id')}")
    print(f"    memory_domain: {meta.get('memory_domain')}")
    print(f"    contents: {contents[0][:100] if contents else 'N/A'}...")
    
    # 检查是否包含"客厅"
    if any("客厅" in c for c in contents):
        print(f"    ⚠️  Contains '客厅'!")
    print()
