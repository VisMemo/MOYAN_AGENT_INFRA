#!/usr/bin/env python3
"""
诊断Memory API写入失败问题
"""
import requests
import json
import time

def test_ensure_collections():
    """创建必要的集合"""
    url = "http://127.0.0.1:8000/admin/ensure_collections"

    print(f"🔧 创建Qdrant集合...")
    try:
        response = requests.post(url, timeout=30)
        print(f"响应状态码: {response.status_code}")
        if response.status_code == 200:
            result = response.json()
            print(f"✅ 集合创建成功: {json.dumps(result, ensure_ascii=False, indent=2)}")
        else:
            print(f"❌ 集合创建失败: {response.status_code}")
            try:
                error_detail = response.json()
                print(f"错误详情: {json.dumps(error_detail, ensure_ascii=False, indent=2)}")
            except:
                print(f"错误文本: {response.text}")
    except Exception as e:
        print(f"❌ 请求异常: {e}")

def test_single_write():
    """测试单条数据写入"""
    url = "http://127.0.0.1:8000/write"

    payload = {
        "entries": [
            {
                "id": "debug-test-001",
                "kind": "semantic",
                "modality": "text",
                "contents": ["测试数据写入"],
                "metadata": {
                    "source": "debug_test",
                    "test": True
                }
            }
        ],
        "upsert": True
    }

    print(f"🔍 测试写入API...")
    print(f"URL: {url}")
    print(f"Payload: {json.dumps(payload, ensure_ascii=False, indent=2)}")

    try:
        response = requests.post(url, json=payload, timeout=30)
        print(f"响应状态码: {response.status_code}")
        print(f"响应头: {dict(response.headers)}")

        if response.status_code == 200:
            result = response.json()
            print(f"✅ 写入成功: {json.dumps(result, ensure_ascii=False, indent=2)}")
        else:
            print(f"❌ 写入失败: {response.status_code}")
            try:
                error_detail = response.json()
                print(f"错误详情: {json.dumps(error_detail, ensure_ascii=False, indent=2)}")
            except:
                print(f"错误文本: {response.text}")

    except Exception as e:
        print(f"❌ 请求异常: {e}")

def test_collections():
    """检查Qdrant集合状态"""
    try:
        collections = ["memory_text", "memory_face", "memory_clip_image", "memory_image", "memory_audio"]

        for collection in collections:
            response = requests.get(f"http://localhost:6333/collections/{collection}")
            print(f"{collection}集合状态: {response.status_code}")
            if response.status_code == 200:
                info = response.json()
                print(f"  向量维度: {info['result']['config']['params']['vectors']['size']}")
                print(f"  向量数量: {info['result']['points_count']}")
            else:
                print(f"  集合不存在或不可访问")

    except Exception as e:
        print(f"❌ 检查集合失败: {e}")

if __name__ == "__main__":
    print("=== Memory API 诊断 ===")
    test_collections()
    print()
    test_ensure_collections()
    print()
    test_collections()  # 再次检查
    print()
    test_single_write()