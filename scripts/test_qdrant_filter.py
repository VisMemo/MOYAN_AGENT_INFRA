#!/usr/bin/env python3
"""测试 Qdrant Filter 是否生效"""

from qdrant_client import QdrantClient
from qdrant_client.models import Filter, FieldCondition, MatchValue

client = QdrantClient(host="127.0.0.1", port=6333)

# 尝试用 Filter 查询 tenant_work
search_filter = Filter(
    must=[
        FieldCondition(
            key="metadata.tenant_id",
            match=MatchValue(value="tenant_work")
        )
    ]
)

# 随便生成一个向量
dummy_vector = [0.1] * 768

result = client.query_points(
    collection_name="memory_text",
    query=dummy_vector,
    query_filter=search_filter,
    limit=10,
    with_payload=True,
).points

print(f"Found {len(result)} results for tenant_work")
for i, point in enumerate(result, 1):
    meta = point.payload.get("metadata") or {}
    print(f"[{i}] tenant_id={meta.get('tenant_id')}, user_id={meta.get('user_id')}")
    
print("\n" + "="*50)
print("Now test querying tenant_home:")

search_filter_home = Filter(
    must=[
        FieldCondition(
            key="metadata.tenant_id",
            match=MatchValue(value="tenant_home")
        )
    ]
)

result_home = client.query_points(
    collection_name="memory_text",
    query=dummy_vector,
    query_filter=search_filter_home,
    limit=10,
    with_payload=True,
).points

print(f"Found {len(result_home)} results for tenant_home")
for i, point in enumerate(result_home, 1):
    meta = point.payload.get("metadata") or {}
    print(f"[{i}] tenant_id={meta.get('tenant_id')}, user_id={meta.get('user_id')}")
