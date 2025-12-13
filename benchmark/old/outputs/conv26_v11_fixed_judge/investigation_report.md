# V11 Fact Pipeline J-Score 深度排查报告

## 1. 核心结论
经过深入排查与修复，V11 系统的真实 J-Score 从 **19.1** 提升至 **50.4**。
此前的极低分（19.1）主要是由于 **评测脚本 Bug** 导致 LLM Judge 无法看到检索到的 Evidence，从而误判所有回答为"幻觉"。

| 指标 | 修复前 (V11 Original) | 修复后 (V11 Fixed) | 旧版 MOYAN (Legacy) |
|------|----------------------|--------------------|---------------------|
| **J-Overall** | **19.1** | **50.4** (+31.3) | 76.4 |
| J-Factuality | 2.0 | 5.4 | - |
| J-Completeness | 1.4 | 4.2 | - |
| J-Temporality | 2.5 | 5.8 | - |

## 2. 根因分析

### A. 评测脚本 Bug (导致 19.1 分的主因)
- **现象**：Judge 给出的理由经常是 "由于检索到的证据为空..."，即使检索系统实际上找到了相关 Facts。
- **原因**：在构建传给 Judge 的 Context 时，`run_benchmark_with_audit.py` 脚本未能将 `evidence_details` 中的 `text` 字段正确映射回 `retrieval.candidates`。导致 Judge 看到的 Evidence 全是空字符串。
- **后果**：
    - 正确的回答被判定为"无证据支持的幻觉"（Factuality=0）。
    - "信息不足"的回答被判定为"未尝试回答"（Score=0）。

### B. 系统真实瓶颈 (导致 50.4 vs 76.4 的差距)
即使修复了 Bug，V11 仍落后于旧版 MOYAN（76.4）。主要原因在于 **Fact 抽取过程中的信息丢失**：

1. **时序信息丢失 (Temporal Loss)**：
   - **Case**: "When did Caroline go to the adoption meeting?"
   - **Ground Truth**: "The friday before 15 July 2023"
   - **V11 Fact**: "Caroline went to a council meeting for adoption..." (无日期)
   - **Legacy Event**: 包含原始对话的时间戳或相对时间上下文。
   - **结果**: V11 回答 "Exact date not specified"，导致 J-Temporality 低分。

2. **细节丢失 (Detail Loss)**：
   - **Case**: "What books has Melanie read?"
   - **Ground Truth**: "Nothing is Impossible", "Charlotte's Web"
   - **V11 Fact**: 未抽取或未检索到具体书名 Fact。
   - **结果**: V11 回答 "Insufficient information"，导致 J-Completeness 低分。

## 3. 典型案例对比 (修复后)

**案例 1: Caroline Adoption (已修复)**
- **Query**: "What is Caroline excited about in the adoption process?"
- **Old Score**: 10.0 (偶然) / 0.0 (Bug)
- **New Score**: **10.0**
- **Reasoning**: Judge 完整看到了 Evidence，认为回答完全基于证据且准确。

**案例 2: Caroline Meeting Date (部分修复)**
- **Query**: "When did Caroline go to the adoption meeting?"
- **Old Score**: 0.0
- **New Score**: **1.5** (Factuality 5.0, Temporality 0.0)
- **Reasoning**: Judge 认可系统找到了会议事件（Factuality 提升），但因缺失日期，Temporality 仍为 0。这是真实的系统能力反映。

**案例 3: Missing Books (真实缺陷)**
- **Query**: "What books has Melanie read?"
- **Score**: **0.0**
- **Reasoning**: 系统确实没找到相关书名，回答"不知道"。这是检索或抽取的真实短板。

## 4. 后续建议
1. **短期**: 确认 V11 的 50.4 分为当前基准。
2. **中期**: 实施 **Event 导入 (Phase 8.2)**。
   - 引入原始 Event 数据可以补全丢失的时间戳和细节。
   - 预期可将 J-Temporality 和 J-Completeness 提升至接近 Legacy 水平 (70+)。
3. **长期**: 优化 Fact 抽取 Prompt，强制保留时间状语和具体实体（如书名）。
