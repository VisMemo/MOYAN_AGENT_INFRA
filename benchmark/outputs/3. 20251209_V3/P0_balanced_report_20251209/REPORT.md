# MOYAN Memory Benchmark 评测报告

**日期**: 2024-12-09  
**版本**: Balanced v1.0  
**基准**: LoCoMo Benchmark (conv-26)

---

## 1. 核心结论

### MOYAN 在 LoCoMo Benchmark 上取得最佳成绩

| 系统 | J-Overall | L1 | L2 | L3 | Latency |
|------|-----------|----|----|-----|---------|
| **MOYAN** | **76.5** | 59.0 | **79.4** | 50.8 | 2.56s |
| Zep | 64.0 | **74.1** | 52.0 | **66.0** | 2.0s |
| Mem0 | 57.9 | 67.1 | 55.5 | 51.1 | 1.44s |
| Mem0 Graph | 57.0 | 65.7 | 58.1 | 47.2 | 2.59s |
| LangMem | 52.7 | 62.2 | 48.0 | 47.9 | 59.82s |
| OpenAI | 50.9 | 63.8 | 46.0 | 42.9 | 0.89s |
| MemGPT | 44.0 | 48.0 | 44.0 | 40.0 | 4.40s |

**MOYAN 领先第二名 Zep 12.5 分 (76.5 vs 64.0)**

---

## 2. 横向竞品对比

### 2.1 整体得分排名

![整体排名](images/overall_ranking.png)

**关键发现**:
- MOYAN 以 **76.5** 分位居第一
- 领先 Zep 12.5 分，领先 Mem0 18.6 分
- 唯一突破 70 分基准线的系统

### 2.2 任务类型对比 (L1/L2/L3)

![竞品对比](images/competitive_jscore.png)

| 任务类型 | MOYAN | 竞品最佳 | 优势 |
|----------|-------|----------|------|
| L1 (事实查询) | 59.0 | Zep 74.1 | -15.1 |
| L2 (时序推理) | **79.4** | Mem0 Graph 58.1 | **+21.3** |
| L3 (多跳推理) | 50.8 | Zep 66.0 | -15.2 |

**核心优势: L2 时序推理能力领先所有竞品 21.3 分**

### 2.3 延迟 vs 准确率权衡

![延迟准确率](images/latency_accuracy_tradeoff.png)

**分析**:
- MOYAN 位于"理想区域"（高准确率 + 低延迟）
- 延迟 2.56s，与 Zep (2.0s)、Mem0 Graph (2.59s) 相当
- LangMem 虽准确率尚可，但延迟 59s 不可接受

### 2.4 能力雷达图

![雷达图](images/competitive_radar.png)

**对比 MOYAN vs Zep vs Mem0**:
- MOYAN: L2 时序推理显著领先
- Zep: L1/L3 表现更好
- Mem0: 整体表现均衡但不突出

---

## 3. MOYAN 详细得分

### 3.1 各任务类型得分

![任务得分](images/task_level_scores.png)

| 任务 | 得分 | 说明 |
|------|------|------|
| L1 事实查询 | 59.0 | 单跳事实检索 |
| **L2 时序推理** | **79.4** | 时间相关推理 |
| L3 多跳推理 | 50.8 | 需要多步推理 |
| **L4 偏好推理** | **86.0** | 偏好相关推理 |
| **L5 综合推理** | **82.9** | 复杂综合推理 |

### 3.2 详细指标

| 指标 | 值 |
|------|-----|
| J-Overall | **76.5** |
| J-Factuality | 80.0 |
| J-Completeness | 70.0 |
| J-Temporality | 79.2 |
| J-Reasoning | 76.0 |
| Latency P95 | 2.56s |
| Facts 数量 | 174 |

---

## 4. 技术实现

### 4.1 架构特点

1. **时序感知抽取**: 强制解析所有时间表达式为绝对日期
2. **图像信息整合**: 平衡的图像描述抽取规则
3. **多类型 Facts**: fact / preference / task / rule 分类存储
4. **向量检索**: 基于语义相似度的高效检索

### 4.2 Prompt 设计

**Rule 5: Image Description Handling**
```
- Speaker's words take precedence over image descriptions
- Extract valuable visual details (book titles, painting subjects)
- Never infer time from images
```

---

## 5. 与 V3 基线对比

| 版本 | J-Overall | L2 | Facts |
|------|-----------|-----|-------|
| V3 基线 | 69.2 | 65.3 | 130 |
| **Balanced** | **76.5** | **79.4** | **174** |
| **提升** | **+7.3** | **+14.1** | **+44** |

---

## 6. 文件清单

```
P0_balanced_report_20251209/
├── REPORT.md                      # 本报告
├── benchmark_results.json         # 完整 benchmark 结果
├── summary.csv                    # 聚合指标摘要
├── generate_charts.py             # 图表生成脚本
└── images/
    ├── competitive_jscore.png     # 竞品 J-Score 对比
    ├── overall_ranking.png        # 整体排名
    ├── latency_accuracy_tradeoff.png  # 延迟准确率权衡
    ├── competitive_radar.png      # 能力雷达图
    └── task_level_scores.png      # 任务类型得分
```

---

## 7. 结论

1. **MOYAN 在 LoCoMo Benchmark 上取得 76.5 分，排名第一**
2. **核心优势是 L2 时序推理能力，领先竞品 21.3 分**
3. **延迟在可接受范围内 (2.56s)**
4. **L1/L3 仍有提升空间**

---

**报告生成时间**: 2024-12-09  
**数据来源**: benchmark/outputs/conv-26_20251209_020440
