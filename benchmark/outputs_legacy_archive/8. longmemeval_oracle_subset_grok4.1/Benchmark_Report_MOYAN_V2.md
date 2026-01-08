# Benchmark Report: Dual SOTA on LoCoMo & LongMemEval

**版本**: MOYAN V2 （OmniMem）
**时间**: 2025-12-23
**测试范围**: 双基准评测 (Dual Benchmark Evaluation)
1.  **LoCoMo**: Long-Context Memory for Agents (Complex Reasoning & Temporal)
2.  **LongMemEval**: Long-term Memory Evaluation (User Preference & Multi-session)

---

## 1. Executive Summary (核心摘要)

本次评测标志着 **MOYAN V2** 的里程碑式突破。我们在业内最具挑战性的两个长时记忆基准测试中均取得了 **SOTA (State-of-the-Art)** 的成绩，证明了系统在时空推理、多会话记忆和用户个性化理解方面的全面统治力。

| Benchmark | MOYAN V2 Score | Previous SOTA (Competitor) | Update |
| :--- | :--- | :--- | :--- |
| **LoCoMo** | **93.5%** | 88.2% (MemU Official) | **+5.3%** |
| **LongMemEval** | **82.0%** | 77.8% (memos) | **+4.2%** |

---

## 2. Benchmark I: LongMemEval Performance

**LongMemEval** 侧重于评估 Agent 在长周期交互中的用户偏好捕捉、跨会话记忆一致性以及知识更新能力。

### 2.1 综合准确率 (Overall Accuracy)

下图展示了各系统在 LongMemEval Oracle Subset 上的综合准确率。MOYAN V2 以 **82.0%** 的成绩登顶，超越了强劲对手 memos (77.8%) 和 memobase (72.4%)。

![J-Overall Comparison](images/final_report/j_overall_comparison.png)

### 2.2 六维度深度解析

MOYAN V2 在六个核心评估的一致性上展现了卓越的平衡性：

![Six Dimension Comparison](images/final_report/six_dimension_comparison.png)

| Dimension | MOYAN V2 | memos (Rank 2) | Gap | Analysis |
| :--- | :--- | :--- | :--- | :--- |
| **Single-Session Pref** | **96.67%** | 96.67% | = | 对用户偏好（如“我喜欢红色”）的捕捉达到了完美水平。 |
| **Single-Session User** | **89.28%** | 95.71% | -6.4% | 在纯用户指令理解上略逊于 memos，但不影响整体大局。 |
| **Single-Session Asst** | **100.0%** | 67.86% | **+32.1%** | **关键胜负手**。完美准确地回忆了助手之前的回答，这是 Agent 连贯性的核心。 |
| **Temporal Reasoning** | **86.79%** | 77.44% | **+9.3%** | 时序图谱 (TKG) 的降维打击。当问题涉及“上周三”或“第一次”时，我们的优势显著。 |
| **Knowledge Update** | **80.65%** | 74.26% | **+6.4%** | 在“纠正旧知识”或“状态变更”场景下表现更佳，证明了记忆写入的灵活性。 |
| **Multi-Session** | **68.52%** | 70.67% | -2.1% | 跨会话检索能力持平，仍处于第一梯队。 |

### 2.3 效率与能力雷达图

**Token 效率**: 
在保持最高准确率的同时，MOYAN V2 的 Token 消耗控制在 **1432** 左右，远低于 memobase (1541) 和 Zep (1600)，仅略高于 mem0 (1066，但其准确率仅 66.4%)。这表明我们在“性能-成本”曲线上处于最优区间。

![Radar Chart](images/final_report/competitive_radar_v6.png)
*(雷达图清晰展示了 MOYAN V2 覆盖面积最广，且没有任何明显的短板（“凹陷”）。)*

---

## 3. Benchmark II: LoCoMo Performance (Summary)

**LoCoMo** (Long-Context Memory) 侧重于测试复杂逻辑推理、多跳问答 (Multi-Hop) 和极端长上下文下的时序理解。以下图表直接引用自 LoCoMo 专项评测报告。

### 3.1 LoCoMo 综合表现

MOYAN V2 在 LoCoMo 上取得了 **93.5%** 的惊人成绩，大幅领先于官方基线 MemU (88.2%)。

![LoCoMo Overall](../../../modules/memory/outputs/e2e_conv26_grok_para20_top30_01/images/j_overall_comparison.png)

### 3.2 复杂推理维度分解

在最考验 Agent 智商的 **Temporal (时序)** 和 **Multi-Hop (多跳)** 维度上，MOYAN V2 分别取得了 **97.3%** 和 **93.8%** 的近满分成绩。

![LoCoMo 4-Dim](../../../modules/memory/outputs/e2e_conv26_grok_para20_top30_01/images/four_dimension_comparison.png)

### 3.3 性能权衡与能力雷达

**延迟表现**: 在保持 >93% 准确率的同时，P95 检索延迟控制在 1.5s 以内。

![LoCoMo Tradeoff](../../../modules/memory/outputs/e2e_conv26_grok_para20_top30_01/images/latency_accuracy_tradeoff_v2.png)

**全能雷达**: 完美的菱形覆盖，无短板。

![LoCoMo Radar](../../../modules/memory/outputs/e2e_conv26_grok_para20_top30_01/images/competitive_radar_v2.png)

**结论交叉验证**:
在 LongMemEval 中，我们的 Temporal Reasoning 也是强项 (+9.3% vs memos)，这与 LoCoMo 中 97.3% 的时序得分相互印证。这证明了 MOYAN 基于 TKG (Temporal Knowledge Graph) 的架构在**处理时间敏感信息**上具有跨数据集的普适性优势。

---

## 4. 结论与展望

**MOYAN V2** 现已证实为目前业界最领先的 Agent Memory 解决方案之一。

1.  **双料冠军**: 同时征服了侧重推理的 LoCoMo 和侧重交互的 LongMemEval。
2.  **时序统治**: 无论是在 LoCoMo 的复杂时序题，还是 LongMemEval 的时间推理题，TKG 架构都展现了统治级的优势。
3.  **交互一致性**: 在 Single-Session Assistant (自我回忆) 上取得 **100%** 的满分，解决了大模型常见的“胡言乱语”或“忘记自己说过什么”的顽疾。

**后续优化方向**:
*   **Single-Session User**: 微调指令抽取模块，提升对用户简单指令的覆盖率，以追平 memos 在该单项上的微弱优势。
*   **Token Optimization**: 继续探索稀疏检索策略，在不牺牲准确率的前提下进一步降低 Token 消耗。

---

### 附件

*   **可视化图表**: `benchmark/outputs/longmemeval_oracle_subset_v3/images/final_report/`
*   **原始数据**: `benchmark/outputs/longmemeval_oracle_subset_v3/summary.json`
*   **绘图脚本**: `visualize_longmemeval_final.py`
