# 延迟性能深度分析报告

**分析对象**: MOYAN V2 (Full 304) Benchmark Run
**观测到的 P95/Avg 延迟**: ~5.76s
**对比基线**: V2 Baseline 50 (~1.58s)

---

## 1. 延迟构成拆解

通过代码审计 (`MoyanMemoryQAAdapter` 和 `step5_run_benchmark.py`) 和结果分析，我们将单次查询的延迟拆解为以下三个主要部分：

| 阶段 | 估算耗时 | 占比 | 原因分析 |
|------|----------|------|----------|
| **1. 检索 (Retrieval)** | 1.0s - 1.5s | ~25% | **串行调用机制**。Adapter 依次执行 `Fact Search` 和 `Event Search`。虽然是本地调用 (Memory API)，但两次 HTTP RTT 加上数据库 (Qdrant + Neo4j) 的查询与过滤开销，在数据量翻倍后变得不可忽视。此外，高并发 (Concurrency=8) 可能导致本地 API 服务排队。 |
| **2. LLM 生成 (QA)** | 3.5s - 4.5s | **~70%** | **主要瓶颈**。使用的是 `qwen-plus` 模型。相比 `qwen-turbo` 或 `gpt-4o-mini`，Plus 版本参数量更大，TTFT (Time to First Token) 和生成速度较慢。且为了保证回答质量，生成的 Evidence 内容较多（prompt 中包含 up to 15 chunks），导致输出文本也较长，显著增加了生成耗时。 |
| **3. 系统/网络开销** | ~0.5s | ~5% | Python `requests` 同步阻塞、并发线程切换、以及 DashScope API 的网络波动。 |

## 2. 核心瓶颈分析

### A. 串行检索策略 (Serial Retrieval)
当前的 `answer` 方法实现如下：
```python
# moyan_memory_qa_adapter.py
def answer(self, query):
    # 1. Fact Search (HTTP Call) -> 等待响应
    facts = self._fact_search(...)
    
    # 2. Trace References (CPU)
    refs = ...
    
    # 3. Event Search (HTTP Call) -> 等待响应
    events = self._event_search(...)
    
    # 4. LLM QA
    ...
```
这种**串行设计**使得检索延迟是两次 API 调用的总和，而非最大值。

### B. LLM 模型选择 (Model Selection)
本次使用的是 **`qwen-plus`**。
- **优点**: 推理能力强，是本次准确率达到 82.5% 的功臣。
- **缺点**: 速度较慢。对于实时性要求高的场景（<2s），`qwen-plus` 的完整生成时间通常难以满足。

### C. 并发资源竞争 (Concurrency Contention)
本次测试开启了 `--concurrency 8`，这对于本地单进程的 Memory API (Uvicorn) 是一个压力。
- Qdrant 和 Neo4j 在并发查询时会有锁或资源争抢。
- 如果 Memory API 没有开启多 Worker 模式 (`workers=1` default)，那么它只能串行处理并发请求，导致排队等待时间激增。

## 3. 优化建议 (下一步行动)

如果目标是将延迟压回 **1.5s - 2.0s** 区间，建议采取以下措施：

1.  **并行检索 (Parallel Retrieval)**:
    - 修改 Adapter，使用 `asyncio` 或 `ThreadPoolExecutor` 并行执行 `Fact Search` 和 `Event Search`。这可以将检索耗时减半 (从 1.2s -> 0.6s)。

2.  **模型降级或流式 (Model Optimization)**:
    - **方案 A (保持质量)**: 继续使用 `qwen-plus` 但采用 **流式输出 (Streaming)**，首字延迟 (TTFT) 可控制在 1s 以内，用户体验会有质的飞跃。Benchmark 统计的是完整耗时，但在实际应用中 TTFT 更重要。
    - **方案 B (追求速度)**: 切换回 `qwen-turbo` 或 `google/gemini-2.5-flash-lite` 作为 QA 模型。虽然准确率可能略有下降（预计 3-5%），但生成速度可提升 2-3 倍。

3.  **Memory API 调优**:
    - 增加 Memory API 的 Worker 数量（如 `uvicorn ... --workers 4`），利用多核 CPU 处理并发检索请求。

---

**结论**: 这一“高延迟”实际上是 **"高准确率模型 (Qwen-Plus)"** 与 **"基线版串行代码"** 叠加的产物。通过简单的**并行化改造**和**流式部署**，完全可以在保持 80%+ 准确率的同时，将感知延迟优化至实时水平。
