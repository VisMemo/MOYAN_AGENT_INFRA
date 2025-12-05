# /// script
# requires-python = ">=3.10"
# dependencies = [
#     "openai",
#     "httpx[socks]",
#     "numpy",
# ]
# ///
"""
Embedding 维度 性能/价格/速度 权衡分析

对比：
1. OpenRouter qwen/qwen3-embedding-8b
2. DashScope text-embedding-v4

测试内容：
1. 不同维度的响应速度
2. 语义相似度保持能力（降维后是否丢失语义）
3. 内存/存储成本估算
"""

import os
import time
import numpy as np
from typing import List, Tuple, Optional

OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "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")
DASHSCOPE_API_KEY = os.getenv("DASHSCOPE_API_KEY", "sk-9cf87146700641cb80564612af7b1733")


def get_embeddings_openrouter(texts: List[str], model: str, dim: int) -> Tuple[List[List[float]], float]:
    """获取 OpenRouter embedding"""
    from openai import OpenAI
    
    client = OpenAI(
        api_key=OPENROUTER_API_KEY,
        base_url="https://openrouter.ai/api/v1"
    )
    
    start = time.time()
    response = client.embeddings.create(
        model=model,
        input=texts,
        dimensions=dim,
    )
    elapsed = time.time() - start
    
    vectors = [item.embedding for item in response.data]
    return vectors, elapsed


def get_embeddings_dashscope(texts: List[str], model: str, dim: Optional[int] = None) -> Tuple[List[List[float]], float]:
    """获取 DashScope embedding（分批处理，batch_size <= 10）"""
    from openai import OpenAI
    
    client = OpenAI(
        api_key=DASHSCOPE_API_KEY,
        base_url="https://dashscope.aliyuncs.com/compatible-mode/v1"
    )
    
    all_vectors = []
    start = time.time()
    
    # 分批处理，每批最多10条
    batch_size = 10
    for i in range(0, len(texts), batch_size):
        batch = texts[i:i+batch_size]
        kwargs = {"model": model, "input": batch}
        if dim:
            kwargs["dimensions"] = dim
        response = client.embeddings.create(**kwargs)
        all_vectors.extend([item.embedding for item in response.data])
    
    elapsed = time.time() - start
    return all_vectors, elapsed


def cosine_similarity(a: List[float], b: List[float]) -> float:
    """计算余弦相似度"""
    a_arr = np.array(a)
    b_arr = np.array(b)
    return float(np.dot(a_arr, b_arr) / (np.linalg.norm(a_arr) * np.linalg.norm(b_arr)))


def run_benchmark(get_fn, model_name: str, dimensions: List[int], test_pairs: List[Tuple[str, str]], runs: int = 5):
    """运行基准测试"""
    all_texts = []
    for a, b in test_pairs:
        all_texts.extend([a, b])
    
    results = {}
    
    for dim in dimensions:
        print(f"\n  📏 维度: {dim}")
        
        # 多次测试
        latencies = []
        all_sims = []
        
        for run in range(runs):
            try:
                vectors, elapsed = get_fn(all_texts, model_name, dim)
                latencies.append(elapsed)
                
                # 计算相似度
                sims = []
                for i in range(0, len(vectors), 2):
                    sim = cosine_similarity(vectors[i], vectors[i+1])
                    sims.append(sim)
                all_sims.append(sims)
                
            except Exception as e:
                print(f"    ⚠️ Run {run+1} 失败: {e}")
                continue
        
        if not latencies:
            print(f"    ❌ 全部失败")
            continue
        
        # 平均相似度
        avg_sims = np.mean(all_sims, axis=0)
        similar_avg = np.mean(avg_sims[:len(test_pairs)//2 + len(test_pairs)%2])  # 前半是相似对
        dissimilar_avg = np.mean(avg_sims[len(test_pairs)//2 + len(test_pairs)%2:])  # 后半是不相似对
        
        # 更精确的分割：前10对相似，后10对不相似
        n_similar = 10
        similar_avg = np.mean(avg_sims[:n_similar])
        dissimilar_avg = np.mean(avg_sims[n_similar:])
        
        discrimination = similar_avg - dissimilar_avg
        
        # 存储成本
        storage_per_vec_kb = dim * 4 / 1024
        storage_1m_gb = dim * 4 * 1_000_000 / (1024**3)
        
        results[dim] = {
            "latency_ms": np.mean(latencies) * 1000,
            "latency_std": np.std(latencies) * 1000,
            "similar_avg": similar_avg,
            "dissimilar_avg": dissimilar_avg,
            "discrimination": discrimination,
            "storage_1m_gb": storage_1m_gb,
            "actual_dim": len(vectors[0]) if vectors else dim,
        }
        
        print(f"      延迟: {results[dim]['latency_ms']:.0f}ms ± {results[dim]['latency_std']:.0f}ms")
        print(f"      相似对: {similar_avg:.4f}, 不相似对: {dissimilar_avg:.4f}, Δ={discrimination:.4f}")
    
    return results


def main():
    # 更多测试对（20对：10对相似 + 10对不相似）
    test_pairs = [
        # ===== 相似对 (10对) =====
        ("What is the meaning of life?", "What is the purpose of existence?"),
        ("Alice went to the park yesterday", "Yesterday, Alice visited the park"),
        ("The weather is nice today", "Today the weather is pleasant"),
        ("I love programming in Python", "Python programming is my favorite"),
        ("Machine learning is fascinating", "I find ML very interesting"),
        ("The cat is sleeping on the couch", "A cat sleeps on the sofa"),
        ("She plays the piano beautifully", "Her piano playing is beautiful"),
        ("The restaurant serves Italian food", "This place offers Italian cuisine"),
        ("He runs five miles every morning", "Every morning he jogs 5 miles"),
        ("The movie was really boring", "That film was quite dull"),
        
        # ===== 不相似对 (10对) =====
        ("What is the meaning of life?", "The cat sat on the mat"),
        ("Alice went to the park yesterday", "Quantum physics is complex"),
        ("The weather is nice today", "I need to buy groceries"),
        ("I love programming in Python", "The ocean is very deep"),
        ("Machine learning is fascinating", "She baked cookies yesterday"),
        ("The restaurant serves Italian food", "My car needs an oil change"),
        ("He runs five miles every morning", "The book has 300 pages"),
        ("She plays the piano beautifully", "The stock market crashed"),
        ("The movie was really boring", "I planted tomatoes in my garden"),
        ("I need to finish my homework", "The mountains are covered in snow"),
    ]
    
    print("=" * 70)
    print("🔬 Embedding 模型 维度权衡分析")
    print("=" * 70)
    print(f"📊 测试样本: {len(test_pairs)} 对 (10相似 + 10不相似)")
    print(f"🔄 每个维度测试 5 次取平均")
    
    # ===== OpenRouter qwen3-embedding-8b 结果（已测试，直接复用）=====
    or_results = {
        512:  {"latency_ms": 2443, "similar_avg": 0.9108, "dissimilar_avg": 0.4071, "discrimination": 0.5037, "storage_1m_gb": 1.91},
        1024: {"latency_ms": 3434, "similar_avg": 0.9063, "dissimilar_avg": 0.3990, "discrimination": 0.5074, "storage_1m_gb": 3.81},
        2048: {"latency_ms": 3400, "similar_avg": 0.9053, "dissimilar_avg": 0.3947, "discrimination": 0.5107, "storage_1m_gb": 7.63},
        4096: {"latency_ms": 3883, "similar_avg": 0.9024, "dissimilar_avg": 0.3805, "discrimination": 0.5219, "storage_1m_gb": 15.26},
        8192: {"latency_ms": 4436, "similar_avg": 0.9023, "dissimilar_avg": 0.3805, "discrimination": 0.5218, "storage_1m_gb": 30.52},
    }
    or_dims = [512, 1024, 2048, 4096, 8192]
    
    print("\n" + "=" * 70)
    print("✅ OpenRouter qwen3-embedding-8b 结果（已缓存）")
    print("=" * 70)
    for dim in or_dims:
        r = or_results[dim]
        print(f"  📏 {dim}d: Δ={r['discrimination']:.4f}, 相似={r['similar_avg']:.4f}, 不相似={r['dissimilar_avg']:.4f}")
    
    # ===== DashScope text-embedding-v4 =====
    print("\n" + "=" * 70)
    print("🚀 测试: DashScope text-embedding-v4")
    print("=" * 70)
    
    # v4 支持的维度：256, 512, 1024, 2048（最高）
    ds_dims = [256, 512, 1024, 2048]
    ds_results = run_benchmark(
        get_embeddings_dashscope,
        "text-embedding-v4",
        ds_dims,
        test_pairs,
        runs=5
    )
    
    # ===== 汇总对比 =====
    print("\n" + "=" * 70)
    print("📊 汇总对比表")
    print("=" * 70)
    
    print("\n【OpenRouter qwen3-embedding-8b】")
    print(f"{'维度':<8} {'延迟(ms)':<12} {'相似对':<10} {'不相似对':<10} {'区分度Δ':<10} {'存储/百万':<12}")
    print("-" * 70)
    for dim in or_dims:
        if dim in or_results:
            r = or_results[dim]
            print(f"{dim:<8} {r['latency_ms']:<12.0f} {r['similar_avg']:<10.4f} {r['dissimilar_avg']:<10.4f} {r['discrimination']:<10.4f} {r['storage_1m_gb']:.2f} GB")
    
    print("\n【DashScope text-embedding-v4】")
    print(f"{'维度':<8} {'延迟(ms)':<12} {'相似对':<10} {'不相似对':<10} {'区分度Δ':<10} {'存储/百万':<12}")
    print("-" * 70)
    for dim in ds_dims:
        if dim in ds_results:
            r = ds_results[dim]
            print(f"{dim:<8} {r['latency_ms']:<12.0f} {r['similar_avg']:<10.4f} {r['dissimilar_avg']:<10.4f} {r['discrimination']:<10.4f} {r['storage_1m_gb']:.2f} GB")
    
    # ===== 分析 =====
    print("\n" + "=" * 70)
    print("💡 分析与建议")
    print("=" * 70)
    
    # 找最佳区分度
    all_results = []
    for dim, r in or_results.items():
        all_results.append(("qwen3-8b", dim, r["discrimination"], r["storage_1m_gb"]))
    for dim, r in ds_results.items():
        all_results.append(("v4", dim, r["discrimination"], r["storage_1m_gb"]))
    
    all_results.sort(key=lambda x: x[2], reverse=True)
    
    print("\n📈 区分度排名 (越高越好):")
    for i, (model, dim, disc, storage) in enumerate(all_results[:5], 1):
        print(f"  {i}. {model} @ {dim}d: Δ={disc:.4f} ({storage:.2f} GB/百万)")
    
    print("""
📝 理论解释：
- 维度越高，向量可表达的语义细节越多，区分度应越高
- 但过高维度可能引入噪声，且边际收益递减
- 如果出现低维度反而更好的情况，可能是：
  1. 样本量不足导致的统计波动
  2. 模型本身的 MRL (Matryoshka) 训练使低维也很强
  3. 测试文本的语义复杂度不足以体现高维优势

🎯 Benchmark 推荐：
- 公平对比: 使用 1024 或 2048 维度（各模型都支持）
- 最高性能: qwen3-embedding-8b @ 4096/8192
- 性价比: text-embedding-v4 @ 1024（DashScope 更便宜）
""")


if __name__ == "__main__":
    main()
