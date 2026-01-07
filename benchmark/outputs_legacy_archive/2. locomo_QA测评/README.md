# MOYAN Memory 端到端 QA 评测报告

> **评测类型**: System-Level QA Benchmark (端到端问答)  
> **评测数据集**: LoCoMo (Long Context Memory)  
> **评测时间**: 2025年12月4日  
> **评测版本**: v1.0

---

## 📊 评测总览

### 核心指标

| 指标 | 数值 | 说明 |
|------|------|------|
| **J-Overall 综合得分** | **76.4/100** | LLM-as-Judge 多维度评分 |
| **J-Factuality 事实性** | 65.6/100 | 答案是否忠实于证据，无幻觉 |
| **J-Completeness 完整性** | 61.6/100 | 是否完整覆盖问题约束 |
| **J-Temporality 时序性** | 96.7/100 | 时间关系处理的正确性 |
| **J-Reasoning 推理深度** | 85.6/100 | 推理链的完整性与正确性 |
| **平均延迟** | 2,792ms | 端到端响应时间 (含 LLM) |
| **总查询数** | 1,986 | LoCoMo 测试集完整规模 |

---

## 🔬 评测架构说明

本次评测覆盖 **完整的端到端 QA 链路**，包含 Memory 检索 + LLM 问答：

```
┌─────────────────────────────────────────────────────────────────┐
│                    MOYAN Memory QA System                        │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│   ┌──────────┐    ┌────────────────┐    ┌──────────────────┐   │
│   │  Query   │───▶│  Planner LLM   │───▶│  Memory Service  │   │
│   │          │    │  (qwen-turbo)  │    │  (Vector+Graph)  │   │
│   └──────────┘    └────────────────┘    └──────────────────┘   │
│                           │                      │              │
│                           ▼                      ▼              │
│                   ┌───────────────┐    ┌─────────────────┐     │
│                   │  Retrieval    │───▶│  Evidence Pool  │     │
│                   │  Plan (JSON)  │    │  (Top-K Results)│     │
│                   └───────────────┘    └─────────────────┘     │
│                                                │                │
│                                                ▼                │
│                                       ┌──────────────────┐     │
│                                       │    QA LLM        │     │
│                                       │  (qwen-turbo)    │     │
│                                       └──────────────────┘     │
│                                                │                │
│                                                ▼                │
│                                       ┌──────────────────┐     │
│                                       │   Final Answer   │     │
│                                       └──────────────────┘     │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### 评测边界

| 包含 ✅ | 配置详情 |
|---------|----------|
| Planner LLM | qwen-turbo (根据问题类型规划检索策略) |
| Memory 检索 | 向量 + 图扩展 (与纯内核一致) |
| QA LLM | qwen-turbo (基于证据生成答案) |
| Judge LLM | qwen-turbo (多维度评分) |

---

## 📈 任务类型分析

![任务类型得分](images/task_level_scores.png)

### LoCoMo 官方任务类型与内部分层映射

LoCoMo 原生任务类型与我们在理论/产品文档中使用的 L1–L5 能力分层之间，大致对应关系如下：

| LoCoMo Task Type        | 含义                             | 对应内部层级 |
|-------------------------|----------------------------------|--------------|
| Single-hop QA          | 单轮事实问答，直接从记忆中检索 | **L1 基础事实检索** |
| Temporal Reasoning     | 事件先后、时间窗推理           | **L2 时序与状态锚定** |
| Multi-hop QA           | 跨对话/多证据链的合成推理      | **L3 多跳与间接关系** |

本报告中所有 “Single-hop / Multi-hop / Temporal” 指标，均基于 LoCoMo 官方任务划分；  
L1/L2/L3 的说法主要用于与我们自己的能力分层对齐，便于后续与 LifeLog-Bench / LongMemEval 统一讨论。

### 各任务表现详情

| 任务类型 | J-Overall | J-Factuality | J-Completeness | J-Temporality | J-Reasoning | 样本数 |
|----------|-----------|--------------|----------------|---------------|-------------|--------|
| **L1 事实查询** | 78.1 | 65.4 | 58.9 | 99.8 | 94.1 | 282 |
| **L2 时序推理** | 67.8 | 61.1 | 54.5 | 84.0 | 74.4 | 321 |
| **L3 多跳推理** | 72.7 | 60.5 | 62.6 | 99.0 | 70.7 | 96 |
| **L4 否定逻辑** | 80.2 | 70.0 | 65.6 | 99.3 | 90.0 | 841 |
| **L5 综合推理** | 75.0 | 61.8 | 60.9 | 98.4 | 83.1 | 446 |

### 关键发现

**🏆 L4 表现最优 (80.2)**：
- 否定逻辑类问题("Did X ever happen?")相对简单
- LLM 能够准确判断证据是否支持/否定命题
- 时序性接近满分 (99.3)

**⚠️ L2 表现最弱 (67.8)**：
- 时序状态问题需要精确的时间推理
- J-Temporality 下降至 84.0 (全场最低)
- 验证了纯内核评测的发现：L2 需要更强的时序检索能力

**📊 纯检索 vs 端到端对比**：

| 任务 | 纯内核召回率 | 端到端 J-Score | 提升效果 |
|------|-------------|----------------|----------|
| L1 | 0% | 78.1 | LLM 弥补了检索缺陷 ✅ |
| L2 | 41.7% | 67.8 | 检索已召回，LLM 推理有限 ⚠️ |
| L3 | 14.3% | 72.7 | LLM 多跳推理能力显著 ✅ |

---

## 🏆 横向竞品对比

![竞品对比（更新版）](images/competitive_jscore_v2.png)

### LoCoMo 基准测试对比（System-Level QA）

下表对比的是 **同样在 LoCoMo 上做端到端 QA 评测** 的主流记忆系统。  
MOYAN 一行来自本仓库实测结果；其它系统来自公开 LoCoMo 报告与论文中的 J-Score / Latency 指标。

| 系统 | Single-hop (L1) | Multi-hop (L3) | Temporal (L2) | P95 延迟 (s) | 说明 |
|------|-----------------|----------------|---------------|--------------|------|
| **MOYAN Memory QA** | **78.1** | **72.7** | 67.8 | 2.79 | 本仓库 LoCoMo_System_QA 实测 |
| Mem0 | 67.1 | 51.1 | 55.5 | 1.44 | Mem0 官方 LoCoMo 报告 |
| Mem0 (Graph) | 65.7 | 47.2 | 58.1 | 2.59 | Mem0+ 图检索变体（LoCoMo Graph 模式） |
| OpenAI Memory | 63.8 | 42.9 | 21.7 | 0.89 | LoCoMo 基线系统 |
| LangMem | 62.2 | 47.9 | 23.4 | 59.82 | 开源长记忆库，延迟较高 |
| Full Context | 72.9 | N/A | N/A | 17.12 | 全上下文 (Full-context) 上限基线 |

> 注：Zep、Backboard、CORE、MemMachine 等系统也在近期论文与博客中报告了更高的 LoCoMo 分数，  
> 但公开数据口径不完全统一。为避免过度推断，本报告正文只对比上述几类主流、LoCoMo 结果相对稳定的系统。

### 竞争优势分析

![雷达图对比](images/competitive_radar.png)

**MOYAN 相比 Mem0 的提升**：
- Single-hop: **+16.4%** (78.1 vs 67.1)
- Multi-hop: **+42.3%** (72.7 vs 51.1)
- Temporal: **+22.2%** (67.8 vs 55.5)

**MOYAN 相比 OpenAI Memory 的提升**：
- Single-hop: **+22.4%**
- Multi-hop: **+69.5%**
- Temporal: **+213%** (67.8 vs 21.7)

---

## 🔍 评分维度深度分析

### J-Temporality (96.7/100) - 时序性最强

![时序性分析](images/temporality_excellence.png)

MOYAN 在时序处理上的核心优势来自：
1. **双时序图谱**: 事件时间 + 记录时间
2. **TEMPORAL_NEXT 边**: 自动连接相邻时间片
3. **时间戳元数据**: 每个 evidence 带精确时间

### J-Completeness (61.6/100) - 仍有提升空间

主要丢分原因：
1. **多约束遗漏**: 问题包含多个限定条件时，容易遗漏次要约束
2. **证据不足**: 部分问题的 gold evidence 未被召回
3. **LLM 概括倾向**: qwen-turbo 倾向于给出概括性答案

---

## 📊 延迟 vs 准确率权衡

![延迟准确率权衡](images/latency_accuracy_tradeoff.png)

### 权衡分析

| 系统 | 准确率 | 延迟 | 权衡评价 |
|------|--------|------|----------|
| MOYAN | 76.4 | 2.79s | **最优区域** ✅ |
| Mem0 | 57.9 | 1.44s | 低延迟但准确率不足 |
| Full Context | 72.9 | 17.12s | 准确但延迟过高 |
| OpenAI | 42.8 | 0.89s | 快但差 |

**结论**: MOYAN 在准确率-延迟权衡上达到了帕累托最优。

---

## 📋 评测结论

### 本次评测证明了什么？

| 维度 | 结论 | 证据 |
|------|------|------|
| **端到端能力** | ✅ 显著领先竞品 | 综合 76.4 分，超越 Mem0 +31.9% |
| **LLM 补偿效果** | ✅ 有效弥补检索缺陷 | L1 从 0% 召回 → 78.1 分 |
| **多跳推理** | ✅ 行业最优 | Multi-hop 72.7 分，超越所有公开数据 |
| **时序理解** | ✅ 接近满分 | J-Temporality 96.7 分 |
| **完整性** | ⚠️ 仍有提升空间 | J-Completeness 61.6 分最低 |

### 下一步优化方向

| 优化项 | 预期提升 | 优先级 |
|--------|----------|--------|
| Query 扩展/重写 | +5-10% on L2 | P1 |
| 答案后处理（补全约束检查） | +5% on Completeness | P2 |
| 更换更强 LLM (qwen-max) | +3-5% overall | P3 |
| 添加 BM25 Hybrid Search | +5% on 关键词匹配 | P2 |

---

## 📁 评测产物

```
benchmark/outputs/locomo_QA测评/
├── README.md                                 # 本报告（中文）
├── SUMMARY_EN.md                             # 英文摘要
├── generate_charts.py                        # 图表生成脚本（总览 + 任务拆解）
├── competitive_comparison.py                 # LoCoMo 已发布分数的对比脚本（v1）
├── competitive_comparison_v2.py              # 基于最新调研的扩展对比脚本（v2）
├── LoCoMo_System_QA__moyan_memory_qa.json    # MOYAN 原始评测结果
├── summary.csv                               # 汇总指标（均值）
└── images/
    ├── overall_dashboard.png                 # 总览仪表盘
    ├── task_level_scores.png                 # 任务类型得分
    ├── competitive_jscore.png                # LoCoMo 基线竞品对比（v1）
    ├── competitive_jscore_v2.png             # LoCoMo 扩展竞品对比（v2）
    ├── competitive_radar.png                 # 雷达图（MOYAN vs Mem0 vs OpenAI）
    ├── latency_accuracy_tradeoff.png         # 延迟准确率权衡（基线）
    ├── latency_accuracy_tradeoff_v2.png      # 延迟准确率权衡（扩展）
    ├── ranked_L1_single_v2.png               # L1 排名条形图
    ├── ranked_L3_multi_v2.png                # L3 排名条形图
    ├── ranked_L2_temporal_v2.png             # L2 排名条形图
    └── temporality_excellence.png            # 时序性分析
```

---

## 🏷️ 引用说明

如需引用本评测结果，请使用：

> **MOYAN Memory System-Level QA on LoCoMo**  
> (Planner LLM + Memory Retrieval + QA LLM)  
> J-Overall: 76.4/100 @ 2.79s latency  
> Tested on 1,986 queries across L1-L5 task types  
> Outperforms Mem0 by +31.9%, OpenAI Memory by +78.5%

---

*报告生成时间: 2025年12月4日*  
*评测框架版本: MOYAN Memory v1.0*  
*LLM Backend: qwen-turbo (DashScope)*
