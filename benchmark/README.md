# MOYAN Benchmark

本目录提供一套标准的评测框架，用于验证 MOYAN 系统在**时空记忆**、**复杂推理**与**端到端问答**上的能力。

---

## 📊 数据链路说明 (Data Pipeline)

### 核心数据流

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                        MOYAN Benchmark 数据链路                              │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                             │
│  locomo10.json (原始 LoCoMo 数据集)                                          │
│       │                                                                     │
│       ▼                                                                     │
│  convert_locomo_unified.py                                                 │
│       │                                                                     │
│       ▼                                                                     │
│  datasets/converted/unified/events_unified.jsonl                            │
│  (包含 prev_event + timeslice 字段)                                          │
│       │                                                                     │
│       ▼                                                                     │
│  import_locomo_unified.py  ──→  /write API (with links)                     │
│       │                                                                     │
│       ├──→ Qdrant (向量存储)                                                 │
│       │                                                                     │
│       └──→ Neo4j (图谱存储)                                                  │
│            • SAID_BY 边 (event → person:speaker)                            │
│            • TEMPORAL_NEXT 边 (prev_event → event)                          │
│            • OCCURS_AT 边 (event → ts:timeslice)                            │
│                                                                             │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 关键数据格式

#### `locomo_graph/events.jsonl` 格式 (正确)
```json
{
  "kind": "event",
  "id": "sample_0_session_1_D1_2",
  "text": "Hey Caroline! Good to see you!",
  "prev_event": "sample_0_session_1_D1_1",
  "timeslice": "sample_0_session_1_ts",
  "participants": ["Melanie"],
  "timestamp": 1683525420.0
}
```

#### Neo4j 存储的边类型
| 边类型 | 方向 | 说明 |
|--------|------|------|
| `TEMPORAL_NEXT` | prev_event → event | 时序链 |
| `SAID_BY` | event → person:speaker | 说话者关系 |
| `OCCURS_AT` | event → ts:timeslice | 时间片归属 |

### ⚠️ 重要说明

1. **使用 `converted/unified/events_unified.jsonl`**，而不是旧的 `locomo/events.jsonl` 或 `locomo_graph/events.jsonl`
   - 旧 `locomo/events.jsonl` 使用 `relations` 数组格式，与当前导入脚本不兼容
   - 统一的 `events_unified.jsonl` 使用 `prev_event` + `timeslice` 字段，是正确格式

2. **使用 `/write` API + links**，而不是 `/graph/v0/upsert`
   - `/write` API 的 `links` 参数支持 `SAID_BY`、`TEMPORAL_NEXT`、`OCCURS_AT` 边类型
   - `/graph/v0/upsert` 的 `rel_label` 字典不支持这些边类型，会被静默丢弃

---

## 🌟 评测体系设计

我们现在的评测体系分为两条明确的主线 (Tracks)，旨在分别评估系统的不同能力：

### 🔬 Track 1: 纯内核评测 (Kernel Benchmark)
*   **目标**: 评估 memory 内核的**纯检索能力**。
*   **测试对象**: `MemoryService` (Vector + BM25 + Graph)。
*   **输入**: Query (文本)。
*   **输出**: 候选列表 (Hits)。
*   **核心指标**: Recall@K, MRR, Hit Rate。
*   **Agent 参与度**: 无 (Zero)。仅测试底层 API 的硬指标。

### 🤖 Track 2: QA Agent 评测 (End-to-End QA Benchmark)
*   **目标**: 评估**LLM 封装的检索智能体**的规划与问答能力。
*   **测试对象**: `MoyanMemoryQAAdapter` (Planner + Executor + QA)。
*   **输入**: 自然语言问题 (L2-L5 复杂任务)。
*   **输出**: 最终自然语言答案。
*   **核心指标**: J-Score (Factuality, Completeness, Temporality, Reasoning)。
*   **Agent 参与度**: 全量 (Full)。Planner 决定如何调用工具，Executor 执行多步检索，QA 合成答案。

---

## 🚀 快速开始

### 1. 准备环境
确保你已安装依赖并启动了 MOYAN Memory 服务。
```bash
cd benchmark
export PYTHONPATH=$PYTHONPATH:..
```

### 2. 数据转换 (Data Conversion)
将 LoCoMo 原始数据转换为 MOYAN 统一格式（events + queries）：
```bash
python benchmark/scripts/convert_locomo_unified.py \
    --input benchmark/datasets/raw/locomo/dataset/locomo10.json \
    --output-dir benchmark/datasets/converted/unified \
    --tenant locomo_bench \
    --user locomo_user
```

### 3. 数据导入 (Data Ingestion)
使用 `/write` API 将统一格式数据写入 Qdrant 和 Neo4j：
```bash
# 确保 MOYAN Memory 服务已启动 (http://localhost:8000)
python benchmark/scripts/import_locomo_unified.py \
  --events benchmark/datasets/converted/unified/events_unified.jsonl \
  --base-url http://localhost:8000
```

> **注意**: 
> - 默认使用 `datasets/converted/locomo_graph/events.jsonl`
> - 会同时写入向量 (Qdrant) 和图谱边 (Neo4j)
> - `import_locomo_full.py` 提供更详细的进度和统计信息

### 4. 验证数据链路 (Verify Data Pipeline)
```bash
python scripts/tools/verify_locomo_graph_neo4j.py
```

### 5. 运行评测 (Run Benchmarks)

#### 运行 Track 1: 纯内核评测
```bash
python scripts/runner.py --config configs/eval_kernel.json
```

#### 运行 Track 2: QA Agent 评测 (启用 LLM-as-Judge)
```bash
export GEMINI_API_KEY="your_api_key_here"  # 或其他 Judge 支持的 Key
python scripts/runner.py --config configs/eval_qa_agent.json --enable-judge
```

---

## 📂 目录结构

```text
benchmark/
├── README.md               # 本文件
├── configs/                # 评测配置文件
│   ├── eval_kernel.json    # Track 1 配置
│   ├── eval_qa_agent.json  # Track 2 配置
│   └── eval_qa_agent_subset_50.json  # 50 条子集测试配置
│
├── scripts/                # 核心脚本
│   ├── runner.py           # 唯一评测执行入口
│   ├── convert_locomo_to_graph.py  # 数据转换 (生成 prev_event/timeslice 格式)
│   ├── import_locomo_full.py       # ✅ 推荐：完整导入脚本 (详细日志)
│   ├── quick_import_locomo.py      # 快速导入脚本
│   ├── run_quick_subset.py         # 快速子集测试
│   └── tools/              # 诊断工具
│       ├── check_locomo_graph_health.py   # 图谱健康检查
│       ├── extract_neo4j_sample.py        # 提取 Neo4j 样本
│       └── verify_locomo_graph_neo4j.py   # 验证数据链路一致性
│
├── datasets/               # 数据集
│   ├── raw/                # 原始数据
│   │   └── locomo/dataset/locomo10.json
│   ├── converted/          # 转换后数据
│   │   ├── locomo_graph/   # ✅ 正确格式 (prev_event + timeslice)
│   │   │   ├── events.jsonl
│   │   │   └── queries.jsonl
│   │   └── locomo/         # ⚠️ 旧格式 (relations 数组，不兼容)
│   └── subsets/            # 子集数据
│
├── adapters/               # 系统适配器
│   ├── moyan_adapter.py           # 底层 MemoryService 适配器
│   ├── moyan_memory_qa_adapter.py # QA Agent 适配器
│   ├── local_adapter.py           # 本地基线
│   ├── mem0_adapter.py            # Mem0 对比
│   └── zep_adapter.py             # Zep 对比
│
├── evaluation/             # 评估逻辑
├── outputs/                # 评测结果输出
├── reports/                # 报告模板
├── sample_data/            # 示例数据
├── tests/                  # 单元测试
│
└── legacy_archive/         # 历史归档 (已废弃的脚本和配置)
    ├── scripts/            # 旧脚本
    │   ├── convert_datasets.py     # 生成 relations 格式 (已废弃)
    │   ├── import_with_graph.py    # 使用 /graph/v0/upsert (边被丢弃)
    │   └── ...
    ├── configs/            # 旧配置
    └── outputs/            # 旧输出
```

---

## 🛠️ 常用命令

### 检查图谱健康度
```bash
python scripts/tools/check_locomo_graph_health.py
```

### 验证数据链路
```bash
python scripts/tools/verify_locomo_graph_neo4j.py
```

### 提取 Neo4j 样本
```bash
python scripts/tools/extract_neo4j_sample.py
```

---

## 📊 评测原则 (Linus' Principles)

1. **Don't lie to yourself**: 不要用正则表达式假装是 Agent。如果要测 Agent，就必须真的调用 LLM Planner。
2. **Separate concerns**: 内核检索能力归内核，Agent 规划能力归 Agent，不要混为一谈。
3. **Reproducibility**: 所有的评测都必须通过 `runner.py + config` 复现，拒绝一次性脚本。
4. **Data pipeline matters**: 确保数据格式与导入脚本匹配，避免边被静默丢弃。

---

## 🔍 故障排查

### Q: Neo4j 中没有 TEMPORAL_NEXT 边？
A: 检查是否使用了正确的数据格式和导入脚本：
- 使用 `locomo_graph/events.jsonl` (有 `prev_event` 字段)
- 使用 `quick_import_locomo.py` (通过 `/write` API)

### Q: 图扩展没有效果？
A: 检查配置中的 `rel_whitelist` 是否包含所需边类型：
```yaml
rel_whitelist: [SAID_BY, TEMPORAL_NEXT, OCCURS_AT, APPEARS_IN]
```

### Q: 验证脚本报错？
A: 确保 Neo4j 服务已启动，连接参数正确：
```bash
bolt://localhost:7687
auth: (neo4j, your_password)
```
