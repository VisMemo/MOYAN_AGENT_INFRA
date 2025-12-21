# Memory Module Benchmark & Experiment Outputs

此目录用于存放 Memory 模块的所有端到端（E2E）实验结果、性能基准测试报告及相关的聚合数据。

> "Bad programmers worry about the code. Good programmers worry about data structures." 在这里，数据结构就是我们的实验记录。

## 1. 核心洞察与权衡 (Core Insights & Trade-offs)

实验不仅是为了获得一个分数，更是为了理解系统的边界。基于当前的实验数据，我们确定了以下核心权衡逻辑：

### A. 质量 vs. 延时 (QA Model Trade-off)
*   **观察**：QA 阶段的模型选择直接决定了最终输出的质量和整体端到端延时。
*   **结论**：
    *   `qwen-flash` (DashScope) 相比 `grok-fast` 在准确率上约有 **3%** 的下降，但显著降低了推理成本和延时。
    *   在高频交互场景下，推荐使用 `qwen-flash`；在对准确率有极致要求的复杂推理场景下，应回归更强的模型。

### B. 召回精度 vs. Token 效率 (Top-K Trade-off)
*   **观察**：`top-k` 的配置决定了上下文注入的丰富度与 Token 消耗。
*   **结论**：
    *   将 `top-k` 从 **30** 降低到 **15**，准确率（Acc）下降了约 **3%**。
    *   **权衡点**：如果系统受到 Context Window 限制或 Token 成本敏感，`top-k=15` 是一个高效的平衡点；若追求极致召回，应固定在 `30` 或以上。

## 2. 目录命名规范 (Naming Convention)

为了避免目录变成垃圾场，所有实验输出必须遵循以下命名格式：
`e2e_[dataset]_[model]_[feature/config]_[version]`

*   **dataset**: 使用的数据集（如 `conv26`）。
*   **model**: 核心模型（如 `qwenflash`, `grok`）。
*   **feature/config**: 本次实验的核心变量（如 `idmerge`, `top15`）。
*   **version**: 实验序号（如 `001`）。

## 3. 标准产出物 (Artifacts)

每个实验目录下应包含以下文件：
*   `results_*.jsonl`: 原始推理结果，包含每条 Query 的详细 Trace。
*   `aggregate_*.json`: 统计学指标（Acc, Recall, Latency, Token Usage）。
*   `report_*.md`: 易于阅读的总结报告，包含对比结论和坏例分析。

---

**Linus 提醒**：如果你无法通过观察这些输出来优化下一行代码，那么这些实验就是垃圾。浪费算力是可耻的，不分析数据则是愚蠢的。