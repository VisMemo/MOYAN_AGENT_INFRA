# LoCoMo Text Memory Pipeline

> 从原始 LoCoMo 对话数据到 Benchmark 评测的完整流程  
> 版本: V3 (Temporal-Aware + Few-Shot)  
> 更新时间: 2025-12-08

---

## 📊 当前评测结果 (V3)

### 核心指标

| 指标 | 数值 | 说明 |
|------|------|------|
| **J-Overall** | **63.1/100** | LLM Judge 综合评分 |
| J-Factuality | 63.0/100 | 事实准确性 |
| J-Completeness | 61.0/100 | 答案完整性 |
| **J-Temporality** | **74.2/100** | 时间推理准确性 ✅ |
| J-Reasoning | 52.0/100 | 推理深度 |
| Recall | 41.7% | Evidence 召回率 |

### 按任务类型分析

| Task | 官方名称 | 得分 | 分析 |
|------|----------|------|------|
| L1 | **Multi-Hop** (跨 Session) | 34.5 | ⚠️ 主要短板 |
| L2 | **Temporal** (时序推理) | 77.2 | ✅ 较强 |
| L3 | **Open-Domain** (常识) | 71.7 | 还行 |
| L4 | **Single-Hop** (单跳检索) | **92.2** | ✅ 最强 |
| L5 | **Adversarial** (对抗性) | 39.8 | 预期内 |

> 详细评测报告见: `outputs/locomo_v3_clean/README.md`

---

## 🔍 问题根因分析

### L1 (Multi-Hop) 分数低的原因

```
L1 低分根因分解:
│
├── 【P0】多模态信息丢失 (~50-60%)
│   ├── 答案在图片中，纯文本无法抽取
│   │   - "Sunsets" 在 BLIP Caption (painting subject)
│   │   - "Nothing is Impossible" 在书封面图片
│   │   - "Rainbow flag" 等符号在图片中
│   └── Evidence 命中但答案错误的主要原因
│
├── 【P1】跨 Session 信息聚合不足 (~20-30%)
│   ├── L1 问题 84.4% 需要跨多个 Session 合成
│   ├── 向量检索返回独立 Facts，缺乏关联
│   └── 图遍历深度/范围有限
│
└── 【P2】其他问题 (~10-20%)
    ├── Evidence ID 标注可能有误 (如 D15_13)
    └── 需要间接推理 (single parent → single)
```

### 证据：即使 Evidence 全部命中，分数仍然为 0

| 问题 | Evidence 命中 | J-Score | 原因 |
|------|---------------|---------|------|
| painted subject | 2/2 ✅ | **0.0** | 答案 "Sunsets" 只在图片 BLIP Caption |
| books read | 2/2 ✅ | 40.0 | "Nothing is Impossible" 在图片中 |

### L5 (Adversarial) 分数低的原因

- 这类问题的 Ground Truth 本身就是 `None`（无法回答）
- 系统倾向于给出答案，而不是说"无法回答"
- 这是预期行为，不是系统缺陷

---

## 🚀 下一步升级方向

### P0: 多模态信息集成

**问题**: ~50% 的 L1 答案在图片中，纯文本无法获取

**方案 A - BLIP Caption 集成** (推荐先做)
```python
# 在 Step 2 抽取时，将 BLIP Caption 作为文本补充
text_with_caption = f"{turn['text']}\n[图片描述: {turn['blip_caption']}]"
```

**方案 B - VLM 直接处理图片**
- 使用 GPT-4V / Gemini Vision 直接理解图片内容
- 成本较高，但效果更好

**预期提升**: L1 +20-30%

---

### P1: 跨 Session 信息聚合

**问题**: 84.4% 的 Multi-Hop 问题需要跨 Session 合成

**方案 A - 增强图遍历**
- 检索到 Fact 后，通过 REFERENCES → Event → OCCURS_AT → TimeSlice 遍历
- 找到同一 TimeSlice 下的相关 Facts

**方案 B - Query 扩展**
- 对 Multi-Hop 类型问题，自动扩展检索范围
- 使用 LLM 重写 Query，增加上下文

**方案 C - Session Summary 利用**
- 生成每个 Session 的摘要节点
- 检索时同时匹配 Session Summary

**预期提升**: L1 +10-15%

---

### P2: 对抗性问题处理

**问题**: L5 问题的 Ground Truth 是 None，系统应该说"无法回答"

**方案**:
- 在 QA Prompt 中增加"信息不足时应回答无法确定"的指令
- 添加置信度阈值，低于阈值时返回"信息不足"

**预期提升**: L5 +15-20%

---

### 升级优先级

| 优先级 | 任务 | 预期提升 | 工作量 |
|--------|------|----------|--------|
| **P0** | BLIP Caption 集成 | L1 +20% | 2h |
| **P1** | 增强图遍历 | L1 +10% | 4h |
| **P1** | Query 扩展 | L1 +5% | 3h |
| **P2** | 对抗性问题处理 | L5 +15% | 2h |
| **P3** | VLM 图片理解 | L1 +30% | 8h |

---

## 📁 目录结构

```
new_benchmark/
├── README.md                       # 本文档
├── scripts/                        # 执行脚本
│   ├── step1_convert_events.py     # 对话 → Event/TimeSlice
│   ├── step2_extract_facts.py      # LLM 抽取 (基础版)
│   ├── step2_extract_facts_v2.py   # LLM 抽取 (Few-Shot 增强版) ⭐
│   ├── step3_build_graph.py        # 合并节点 + 生成边
│   ├── step4_import_to_db.py       # 导入数据库
│   ├── step5_run_benchmark.py      # 运行评测
│   ├── run_pipeline.sh             # 一键运行脚本 ⭐
│   └── schema.py                   # 数据结构定义
├── data/
│   └── locomo/                     # LoCoMo 数据集
│       ├── raw/locomo10.json       # 原始数据 (10 个对话)
│       ├── step1_events/conv26/    # Step 1 输出
│       ├── step2_facts/conv26_v3/  # Step 2 输出 (V3 版本)
│       └── step3_graph/conv26_v3/  # Step 3 输出
└── outputs/
    └── locomo_v3_clean/            # 评测报告 + 图表
        ├── README.md               # 详细评测报告
        ├── benchmark_results.json
        ├── generate_charts.py
        └── images/                 # 可视化图表
```

---

## 🚀 快速开始

### 一键运行 (推荐)

```bash
cd benchmark/new_benchmark/scripts

# 完整运行 (含数据库重置 + LLM 抽取 + 评测)
./run_pipeline.sh conv-26

# 跳过 LLM 抽取 (使用已有数据，更快)
./run_pipeline.sh conv-26 --skip-extract

# 只运行导入和评测
./run_pipeline.sh conv-26 --skip-extract
```

### 分步运行

```bash
cd benchmark/new_benchmark

# Step 1: 转换 Event/TimeSlice
python scripts/step1_convert_events.py \
    --input data/locomo/raw/locomo10.json \
    --output-dir data/locomo/step1_events/conv26 \
    --sample-filter conv-26

# Step 2: LLM 抽取 (V2 Few-Shot)
python scripts/step2_extract_facts_v2.py \
    --input data/locomo/raw/locomo10.json \
    --output data/locomo/step2_facts/conv26_v3/facts.jsonl \
    --sample-filter conv-26 \
    --model google/gemini-2.5-flash

# Step 3: 构建图谱
python scripts/step3_build_graph.py \
    --events data/locomo/step1_events/conv26/events.jsonl \
    --facts data/locomo/step2_facts/conv26_v3/facts.jsonl \
    --output-dir data/locomo/step3_graph/conv26_v3

# Step 4: 导入数据库
python scripts/step4_import_to_db.py \
    --entries data/locomo/step3_graph/conv26_v3/all_entries.jsonl \
    --links data/locomo/step3_graph/conv26_v3/all_links.jsonl

# Step 5: 运行评测
python scripts/step5_run_benchmark.py \
    --queries data/locomo/step1_events/conv26/queries.jsonl \
    --output-dir outputs/conv26_test \
    --enable-judge
```

---

## 📈 Pipeline 流程图

```
┌─────────────────────────────────────────────────────────────────┐
│                    V3 Text Memory Pipeline                       │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  locomo10.json ─────┬──────────────────────────────────────┐    │
│        │            │                                      │    │
│        ▼            ▼                                      │    │
│  ┌──────────┐  ┌──────────────┐                           │    │
│  │ Step 1   │  │ Step 2 (V2)  │                           │    │
│  │ Convert  │  │ Extract Facts│                           │    │
│  │ Events   │  │ Few-Shot     │                           │    │
│  └────┬─────┘  └──────┬───────┘                           │    │
│       │               │                                    │    │
│       │    events.jsonl + facts.jsonl                     │    │
│       │               │                                    │    │
│       └───────┬───────┘                                    │    │
│               ▼                                            │    │
│        ┌──────────────┐                                    │    │
│        │ Step 3       │                                    │    │
│        │ Build Graph  │  → UUID 转换                       │    │
│        │              │  → 关系类型映射                    │    │
│        └──────┬───────┘                                    │    │
│               │                                            │    │
│               ▼                                            │    │
│        ┌──────────────┐                                    │    │
│        │ Step 4       │                                    │    │
│        │ Import to DB │  → Qdrant (向量)                   │    │
│        │              │  → Neo4j (图)                      │    │
│        └──────┬───────┘                                    │    │
│               │                                            │    │
│               ▼                                            │    │
│        ┌──────────────┐                                    │    │
│        │ Step 5       │                                    │    │
│        │ Benchmark    │  → J-Score 评测                    │    │
│        │              │  → 生成报告                        │    │
│        └──────────────┘                                    │    │
│                                                            │    │
└─────────────────────────────────────────────────────────────────┘
```

---

## 📋 LoCoMo 任务类型说明

| Category | 官方名称 | 说明 | conv-26 数量 |
|----------|----------|------|--------------|
| **L1** | Multi-Hop | 需要跨**多个 Session** 合成信息 | 32 (84% 跨 Session) |
| **L2** | Temporal Reasoning | **时间相关**推理 | 37 |
| **L3** | Open-Domain | 需要**常识/世界知识** | 13 |
| **L4** | Single-Hop | **单 Session** 简单事实检索 | 70 |
| **L5** | Adversarial | **对抗性问题** (答案为 None) | 47 |

---

## 🔧 已解决的工程问题

### 问题 1: 代理拦截

```bash
# 现象: 502 Bad Gateway
# 解决: run_pipeline.sh 自动设置 NO_PROXY="*"
```

### 问题 2: Qdrant ID 格式

```bash
# 现象: "conv-26_session_1_ts is not a valid point ID"
# 解决: Step 3 统一转换为 UUID，原始 ID 保留在 metadata
```

### 问题 3: 关系类型映射

| 原类型 | 映射后 | 语义 |
|--------|--------|------|
| BELONGS_TO | OCCURS_AT | Event → TimeSlice |
| DERIVED_FROM | REFERENCES | Fact → Event |
| CONTAINS | PART_OF (反转) | Fact → TimeSlice |

### 问题 4: 数据库脏数据

```bash
# 现象: 召回率越来越低
# 解决: run_pipeline.sh 自动重置 Qdrant + Neo4j
```

---

## 🔬 V3 版本改进

### Prompt 改进 (step2_extract_facts_v2.py)

1. ✅ Few-Shot Example - `temporal_grounding` 稳定输出
2. ✅ Speaker 使用具体名字 (Caroline/Melanie)
3. ✅ 强制在 statement 中包含绝对日期
4. ✅ 时间计算示例 ("last Friday" → "2023-05-06")

### 效果对比

| 指标 | V1 (lite) | V2 (flash) | V3 (Few-Shot) |
|------|-----------|------------|---------------|
| Facts 数量 | 105 | 154 | **165** |
| temporal_grounding 有值 | 0% | 0% | **35.8%** |
| Speaker 使用名字 | 0% | 混合 | **100%** |

---

## 📚 相关文档

- [评测报告](outputs/locomo_v3_clean/README.md) - 详细结果 + 竞品对比图表
- [LoCoMo 官方](https://snap-research.github.io/locomo/) - 数据集说明
- [MOYAN Memory API](../../modules/memory/README.md) - 内存服务文档
