# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "openai",
#     "httpx[socks]",
# ]
# ///
"""
测试 OpenRouter Embedding API 连接 - Qwen3-embedding-8b
"""

import os

# 从 .env 文件或环境变量获取 API Key
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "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")

def test_openrouter_embedding():
    """测试 OpenRouter embedding 模型"""
    from openai import OpenAI
    
    client = OpenAI(
        api_key=OPENROUTER_API_KEY,
        base_url="https://openrouter.ai/api/v1"
    )
    
    test_texts = [
        "What is the meaning of life?",
        "生命的意义是什么？",
        "Alice and Bob went to the park yesterday.",
    ]
    
    # 测试 qwen3-embedding-8b（最高维度 8192）
    models_to_try = [
        ("qwen/qwen3-embedding-8b", 8192),   # 最高维度
        ("qwen/qwen3-embedding-8b", 4096),   # 中等维度
        ("qwen/qwen3-embedding-8b", 2048),   # 较低维度
    ]
    
    print(f"🔗 测试 OpenRouter Embedding API - Qwen3-embedding-8b")
    print(f"🌐 Endpoint: https://openrouter.ai/api/v1")
    print("=" * 50)
    
    for model, dim in models_to_try:
        print(f"\n📦 测试模型: {model} (请求维度: {dim})")
        print("-" * 50)
        
        try:
            response = client.embeddings.create(
                model=model,
                input=test_texts,
                dimensions=dim,
            )
            
            print(f"✅ 连接成功!")
            print(f"📊 返回 {len(response.data)} 个向量")
            print(f"📏 向量维度: {len(response.data[0].embedding)}")
            print(f"🔢 Token 使用: {response.usage.total_tokens if response.usage else 'N/A'}")
            
            for i, (text, emb_data) in enumerate(zip(test_texts, response.data)):
                vec = emb_data.embedding
                print(f"  文本 {i+1}: \"{text[:30]}...\"")
                print(f"    → 向量前5维: [{vec[0]:.6f}, {vec[1]:.6f}, {vec[2]:.6f}, {vec[3]:.6f}, {vec[4]:.6f}]")
            
            print("-" * 50)
            print(f"🎉 {model} @ {dim}d 可用!")
            
        except Exception as e:
            print(f"❌ {model} @ {dim}d 不可用: {e}")


if __name__ == "__main__":
    test_openrouter_embedding()
