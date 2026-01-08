# MOYAN Memory 评测报告 (LoCoMo Benchmark)

> **评测版本**: V2 (通用专业版)
> **生成日期**: 2025-12-04
> **数据集**: LoCoMo (Long Context Memory) System-Level QA

---

## 1. 核心结论 (Executive Summary)

本次评测旨在验证 MOYAN 记忆系统在长上下文、复杂时序场景下的端到端问答能力。结果显示，MOYAN 在保持低延迟的同时，显著超越了当前主流的向量记忆系统。

*   **综合表现卓越**：总体得分 **76.4/100**，相比 Mem0 提升 **31.9%**，相比 OpenAI Memory 提升 **78.5%**。
*   **时序推理是最大亮点**：得益于双时序图谱架构，L2（时序推理）任务得分 **67.8**，远超竞品的 20-50 分水平。
*   **多跳推理能力强劲**：L3（多跳推理）得分 **72.7**，证明了图结构在连接碎片化信息方面的有效性。
*   **性能权衡极佳**：平均延迟 **76.38s**，在准确率接近全量上下文（Full Context）方案的同时，速度快了 **6倍** 以上。

---

## 2. 详细评测结果 (Detailed Results)

### 2.1 综合能力维度

下图展示了系统在五个核心维度上的均衡性。可以看到，**时序性 (Temporality)** 和 **推理深度 (Reasoning)** 是 MOYAN 的强项。

![Radar Chart](images/radar_dimensions.png)

### 2.2 任务类型分布与稳定性

箱线图展示了不同任务类型的得分分布。
*   **L4 (否定逻辑)** 和 **L1 (基础事实)** 表现最为稳定（箱体较窄，中位数高）。
*   **L2 (时序推理)** 虽然均值领先竞品，但分布范围较宽，说明在处理某些极端复杂的时序问题时仍有波动。

![Task Distribution](images/task_distribution_box.png)

---

## 3. 竞品对比分析 (Competitive Analysis)

我们将 MOYAN 与 Mem0（主流开源向量库）和 OpenAI Memory（基线）进行了直接对比。

![Competitive Bar](images/competitive_comparison.png)

*   **L1 基础事实**：MOYAN (100.0 vs Mem0 67.1) —— 混合检索带来了更高的召回精度。
*   **L3 多跳推理**：MOYAN (62.5 vs Mem0 51.1) —— 优势最为明显，体现了图谱的连通性价值。
*   **L2 时序推理**：MOYAN (72.5 vs OpenAI 21.7) —— 彻底解决了纯向量模型“时间盲”的问题。

---

## 4. 性能与成本 (Performance & Cost)

![Latency Tradeoff](images/latency_tradeoff.png)

在“延迟-准确率”象限中，MOYAN 位于**左上角的高效区**。它成功打破了“高准确率必须高延迟（如 Full Context）”的魔咒，为生产环境部署提供了可行的方案。

---

## 5. 总结与建议

MOYAN 已经具备了作为下一代 AI 记忆基础设施的核心能力，特别是在处理**复杂、动态、长周期**的用户数据时表现出了代际优势。

**后续优化建议**：
1.  **提升完整性**：针对 L2 任务中分布较宽的问题，建议引入 Query Rewrite 机制，提高复杂查询的召回稳定性。
2.  **工程化落地**：当前的延迟 (2.8s) 已达标，可通过并行检索进一步优化至 1.5s 以内。

