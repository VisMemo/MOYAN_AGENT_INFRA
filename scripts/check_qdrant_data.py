#!/usr/bin/env python3
"""检查 Qdrant 中的数据是否正确写入"""

import asyncio
from qdrant_client import QdrantClient

async def main():
    client = QdrantClient(host="127.0.0.1", port=6333)
    
    # 获取所有集合
    collections = client.get_collections()
    print(f"Collections: {collections}")
    
    # 检查 memory_text 集合
    try:
        collection_info = client.get_collection("memory_text")
        print(f"\nmemory_text collection info:")
        print(f"  Points count: {collection_info.points_count}")
        
        # 滚动查看一些点
        if collection_info.points_count > 0:
            scroll_result = client.scroll(
                collection_name="memory_text",
                limit=100,  # 增加 limit 以便找到我们的数据
                with_payload=True,
                with_vectors=False,
            )
            
            print(f"\nScanning for benchmark_v1 data (tenant_home/tenant_work)...")
            found_count = 0
            
            for point in scroll_result[0]:
                payload = point.payload or {}
                meta = payload.get("metadata") or {}
                tenant_id = meta.get("tenant_id")
                
                # 只显示本次实验的数据
                if tenant_id in ("tenant_home", "tenant_work"):
                    found_count += 1
                    if found_count <= 5:  # 只打印前5条详情
                        print(f"\n  ID: {point.id}")
                        print(f"    tenant_id: {tenant_id}")
                        print(f"    user_id: {meta.get('user_id')}")
                        print(f"    memory_domain: {meta.get('memory_domain')}")
                        print(f"    entities: {meta.get('entities')}")
                        print(f"    contents: {payload.get('contents', [])[:100]}...")
            
            print(f"\nFound {found_count} entries matching benchmark tenants in the first batch.")
    except Exception as e:
        print(f"Error checking memory_text: {e}")

if __name__ == "__main__":
    asyncio.run(main())
