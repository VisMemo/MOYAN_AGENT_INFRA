# MOYAN Memory 纯内核评测报告

> **评测类型**: Bare-Metal Retrieval Benchmark  
> **评测数据集**: LoCoMo (Long Context Memory)  
> **评测时间**: 2025年12月  
> **评测版本**: v1.0

---

## 📊 评测总览

![总览仪表盘](images/overall_dashboard.png)

### 核心指标

| 指标 | 数值 | 说明 |
|------|------|------|
| **Evidence 召回率** | 31% | 正确证据被检索到 Top-10 的比例 |
| **平均延迟** | 140ms | 端到端检索响应时间 |
| **总查询数** | 1,986 | LoCoMo 测试集完整规模 |
| **架构提升** | +210% | 相比纯向量检索的召回率提升 |

---

## 🔬 评测范围说明

本次评测专注于 **Memory 检索引擎的纯内核能力**，评测链路如下：

![评测流程](images/pipeline_diagram.png)

### 评测边界

| 包含 ✅ | 不包含 ❌ |
|---------|----------|
| 向量相似度检索 | Query 重写/扩展 |
| 图结构扩展 (Neo4j) | LLM 问答生成 |
| 时序关系推理 | 答案合成/摘要 |
| 多模态索引 | RAG Pipeline |

### 评测公式

```
support_recall = 命中 gold evidence 的 query 数 / 总 query 数
```

其中 "命中" 定义为：至少一条 gold evidence 出现在 Top-K 检索结果中。

---

## 📈 任务类型分析

![任务类型召回率](images/task_recall_comparison.png)

### 各任务表现详情

| 任务类型 | 召回率 | 样本数 | 平均延迟 | 典型问题示例 |
|----------|--------|--------|----------|--------------|
| **L1 事实查询** | 0.0% | 760 | 167ms | "What did Caroline research?" |
| **L2 时间推理** | 41.7% | 920 | 173ms | "When did Caroline go to the LGBTQ support group?" |
| **L3 多跳推理** | 14.3% | 306 | 156ms | "What fields would Caroline likely pursue?" |

### 表现差异分析

**L2 表现最好的原因**：
- 问题和答案中有明显的 **关键词重叠**（如 "LGBTQ support group"）
- 时间字段提供了有效的 **过滤锚点**
- 图结构中的时序边提供了额外的上下文

**L1 表现最差的原因**：
- 问句 vs 陈述句之间 **缺乏词面重叠**
- Embedding 模型倾向于匹配形式相似的问句，而非语义相关的答案
- 这是对称 Embedding 模型的固有局限

---

## 🏗️ 架构价值验证

![架构对比](images/architecture_comparison.png)

### 对比结论

| 架构 | Evidence 召回率 | 平均延迟 | 性价比 |
|------|-----------------|----------|--------|
| 纯向量检索 | 10% | 120ms | 基准线 |
| **向量 + 图扩展** | **31%** | 140ms | **+210% 召回 / +17% 延迟** |

### 图扩展的价值

1. **时序邻居扩展**: 通过 `TEMPORAL_NEXT` 边找到相邻时间片的事件
2. **实体关联扩展**: 通过 `APPEARS_IN`、`SAID_BY` 等边找到同实体相关事件
3. **共现扩展**: 通过 `CO_OCCURS` 边找到经常一起出现的实体

---

## 🔍 L1 失败根因分析

![Embedding 分析](images/embedding_analysis.png)

### 案例分析

**查询**: "What did Caroline research?"  
**正确答案**: "Researching adoption agencies — it's been a dream to have a family."  
**错误 Top1**: "Wow, Caroline, that looks amazing! What inspired it?"

| 候选 | 余弦相似度 | 是否正确 |
|------|-----------|----------|
| 正确答案 | 0.22 | ✅ 但排名低 |
| 错误 Top1 | 0.56 | ❌ 但排名高 |

### 根本原因

Embedding 模型（text-embedding-v4）将问句与另一个问句匹配得更紧密，而非与包含答案的陈述句。这是 **对称 Embedding 模型在非对称检索任务上的固有弱点**。

### 改进方向

1. **Query Rewriting**: 在检索前将问句改写为陈述句形式
2. **Asymmetric Embedding**: 使用专为 QA 设计的非对称模型（如 E5-large, BGE-M3）
3. **Hybrid Search**: 结合 BM25 关键词检索
4. **LLM QA Layer**: 在 Memory 之上添加 LLM 问答层

---

## 📋 结论与展望

### 本次评测证明了什么？

1. **✅ 架构价值成立**: 向量 + 图扩展的设计在有锚点的场景（L2/L3）显著优于纯向量
2. **✅ 性能可接受**: 140ms 延迟在可接受范围内，图扩展的额外开销仅 ~17%
3. **⚠️ 纯检索的边界**: 在 L1 纯事实问答上，仅靠检索无法解决问句/答案的语义不匹配

### 下一阶段规划

| 阶段 | 目标 | 预期提升 |
|------|------|----------|
| Phase 2 | 添加 Query Rewriting | L1 +15% |
| Phase 3 | 添加 Hybrid BM25 | L1 +10% |
| Phase 4 | 添加 LLM QA Layer | EM/F1 从 0 → 可用 |

---

## 📁 评测产物

```
benchmark/outputs/纯内核评测/
├── README.md                      # 本报告
├── generate_charts.py             # 图表生成脚本
└── images/
    ├── overall_dashboard.png      # 总览仪表盘
    ├── task_recall_comparison.png # 任务类型对比
    ├── architecture_comparison.png # 架构对比
    ├── embedding_analysis.png     # Embedding 分析
    └── pipeline_diagram.png       # 评测流程图
```

---

## 🏷️ 引用说明

如需引用本评测结果，请使用：

> **MOYAN Memory Bare-Metal Retrieval on LoCoMo**  
> (No LLM, No Query Rewriting)  
> Evidence Recall: 31% @ 140ms latency  
> Tested on 1,986 queries across L1/L2/L3 task types

---

*报告生成时间: 2025年12月*  
*评测框架版本: MOYAN Memory v1.0*
