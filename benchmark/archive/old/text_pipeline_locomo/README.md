# LoCoMo Text Fact Pipeline - 阶段性报告

> 版本：v11_embedding_fixed | 日期：2025-12-07

## 1. 概述

本管线将 LoCoMo 长对话数据按「文本记忆统一接入方案」接入 MOYAN 时空知识图谱（STK），实现从原始对话到结构化事实的完整链路。

### 1.1 目标

- 从多轮对话中抽取长期有用的记忆（Fact/Preference/Task/Rule）
- 构建 TimeSlice → Fact → Event 的图结构
- 通过 STATED_BY 边关联说话人身份
- 添加 Session Summary 提升全局语义召回
- 验证「语义事实检索」对 QA 任务的提升效果

### 1.2 文件结构与作用

Pipeline 由以下脚本按顺序执行组成：

| 步骤 | 脚本 | 作用 |
|------|------|------|
| Step 1 | `locomo_fact_extractor.py` | **开采**：从原始对话文本中挖掘原子事实 (FactItem)，执行时空解析。 |
| Step 2 | `locomo_fact_to_graph.py` | **转换**：将扁平的 FactItem 转换为图谱节点 (Entry) 和边 (Link)，生成稳定 UUID。 |
| Step 3 | `generate_session_summary.py` | **宏观**：生成 Session 级别的全局摘要，填补微观 Fact 与宏观 Event 间的语义空白。 |
| Step 4 | `supplement_speaker_graph.py` | **建图**：补充 Speaker 节点和 `STATED_BY` 边，将“事”与“人”关联起来。 |
| Step 5 | `prepare_full_import.py` | **打包**：将所有零散文件 (Event, Fact, Summary, Speaker, Links) 打包成最终导入包。 |
| Step 6 | `import_locomo_facts.py` | **运输**：通过 HTTP 接口将数据写入 Memory 服务，处理 ID 映射和网络代理问题。 |

### 1.3 当前状态

| 阶段 | 状态 | 说明 |
|------|------|------|
| 数据抽取 | ✅ 完成 | 10 samples, 2576 facts |
| Schema 对齐 | ✅ 完成 | STATED_BY/Entity/provenance |
| Session Summary | ✅ 完成 | LLM 生成高质量会话摘要 |
| Embedding 修复 | ✅ 完成 | dim 2048→1536 |
| 数据导入 | ✅ 完成 | conv-26: 601 entries + 821 links |
| Benchmark | ✅ 完成 | Evidence 48%, 有效回答 70% |

---

## 2. 系统架构

### 2.1 完整数据流转

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           Stage 1: 原始数据                                      │
├─────────────────────────────────────────────────────────────────────────────────┤
│  benchmark/datasets/raw/locomo/dataset/locomo10.json                           │
│  ├── 10 samples (conv-26, conv-30, conv-41, ...)                               │
│  ├── 每个 sample 包含 ~18 sessions 的多轮对话                                    │
│  └── 总计 ~5882 turns                                                           │
└─────────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           Stage 2: 事实抽取 (LLM)                                │
├─────────────────────────────────────────────────────────────────────────────────┤
│  脚本: locomo_fact_extractor.py                                                 │
│  模型: google/gemini-2.5-flash-lite (via OpenRouter)                           │
│  策略: 分批抽取 (5 sessions/batch)，避免输出截断                                  │
│                                                                                 │
│  输出: facts_raw.jsonl                                                          │
│  类型分布: fact(59%) | preference(27%) | rule(8%) | task(6%)                    │
└─────────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           Stage 3: Session Summary 生成                          │
├─────────────────────────────────────────────────────────────────────────────────┤
│  脚本: generate_session_summary.py                                              │
│  模型: google/gemini-2.0-flash-lite-001 (via OpenRouter)                        │
│                                                                                 │
│  输出: session_summary.json                                                      │
│  内容: 主要话题、关键事件、偏好习惯、任务计划、关系动态                            │
└─────────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           Stage 4: 数据整合与准备                                │
├─────────────────────────────────────────────────────────────────────────────────┤
│  脚本: prepare_full_import.py                                                   │
│                                                                                 │
│  输出: full_import/                                                              │
│    ├── all_entries.jsonl (601 条: 2 Speaker + 598 Fact + 1 Summary)            │
│    └── all_links.jsonl (821 条: REFERENCES + SAID_BY)                          │
└─────────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           Stage 5: 数据库写入                                    │
├─────────────────────────────────────────────────────────────────────────────────┤
│  脚本: import_locomo_facts.py                                                   │
│  API: POST /write { entries: [...], links: [...] }                             │
│                                                                                 │
│  处理流程:                                                                       │
│    1. Normalize: 生成 UUID，补充 created_at/hash                                │
│    2. Enrich: 计算 importance/stability/ttl                                     │
│    3. 向量写入: embed_text(contents[0]) → Qdrant                                │
│    4. 图写入: MERGE 节点/边 → Neo4j                                              │
└─────────────────────────────────────────────────────────────────────────────────┘
                                      │
                                      ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                           Stage 6: Benchmark 测试                                │
├─────────────────────────────────────────────────────────────────────────────────┤
│  脚本: run_benchmark_with_audit.py                                              │
│  查询: queries_conv26.jsonl (1986 条 QA，采样 20 条测试)                         │
│                                                                                 │
│  测试流程:                                                                       │
│    1. Planner LLM 分析查询，选择 API 组合                                        │
│    2. 执行检索 API（Fact 优先 + REFERENCES 回溯）                                │
│    3. QA LLM 基于 evidence 生成答案                                              │
│    4. 计算 metrics (Evidence 命中率, 有效回答率)                                 │
└─────────────────────────────────────────────────────────────────────────────────┘
```

### 2.2 QA Adapter 检索架构

```
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              QA Adapter 检索流程                                 │
├─────────────────────────────────────────────────────────────────────────────────┤
│                                                                                 │
│   Query                                                                         │
│     │                                                                           │
│     ▼                                                                           │
│   ┌─────────────────────────────────────────────────────────────┐              │
│   │ Step 1: Planner LLM (qwen-turbo)                            │              │
│   │         分析查询类型，选择 API 组合                          │              │
│   └─────────────────────────────────────────────────────────────┘              │
│     │                                                                           │
│     ▼                                                                           │
│   ┌─────────────────────────────────────────────────────────────┐              │
│   │ Step 2: search_facts (必调)                                 │              │
│   │         向量检索 Fact 节点（含 Summary）                     │              │
│   │         → 返回语义相关的 Facts                               │              │
│   └─────────────────────────────────────────────────────────────┘              │
│     │                                                                           │
│     ▼                                                                           │
│   ┌─────────────────────────────────────────────────────────────┐              │
│   │ Step 3: trace_references (必调)                             │              │
│   │         通过 REFERENCES 边回溯原始 Event                     │              │
│   │         Fact.source_turn_ids → Event.dia_id                 │              │
│   └─────────────────────────────────────────────────────────────┘              │
│     │                                                                           │
│     ▼                                                                           │
│   ┌─────────────────────────────────────────────────────────────┐              │
│   │ Step 4: search_events (必调)                                │              │
│   │         向量检索 Event 节点（原始对话）                       │              │
│   └─────────────────────────────────────────────────────────────┘              │
│     │                                                                           │
│     ▼                                                                           │
│   ┌─────────────────────────────────────────────────────────────┐              │
│   │ Step 5: 追加 API (Planner 选择)                             │              │
│   │   ├─ timeline_summary   → 时间相关问题 (When did...)        │              │
│   │   ├─ entity_event_anchor → 实体动作问题 (What did X do...)  │              │
│   │   └─ speech_search      → 关键词搜索                        │              │
│   └─────────────────────────────────────────────────────────────┘              │
│     │                                                                           │
│     ▼                                                                           │
│   Evidence List (合并去重，按 score 排序)                                        │
│     │                                                                           │
│     ▼                                                                           │
│   QA LLM (qwen-turbo) → Answer                                                  │
│                                                                                 │
└─────────────────────────────────────────────────────────────────────────────────┘
```

---

## 3. Embedding 设计

### 3.1 配置

```yaml
# modules/memory/config/memory.config.yaml
vector_store:
  embedding:
    provider: openrouter
    model: openai/text-embedding-3-small
    dim: 1536                    # 关键：必须匹配模型原生维度
    api_key: "sk-or-v1-..."
    normalize: true
    batch_size: 32
    distance: cosine
```

### 3.2 Embedding 流程

```
Entry.contents[0]
       │
       ▼
┌─────────────────────────────────────────────────────────────────┐
│ OpenRouter API                                                   │
│   POST https://openrouter.ai/api/v1/embeddings                  │
│   {                                                              │
│     "model": "openai/text-embedding-3-small",                   │
│     "input": "Caroline is researching adoption agencies..."     │
│   }                                                              │
└─────────────────────────────────────────────────────────────────┘
       │
       ▼
   [1536 维向量]
       │
       ▼
┌─────────────────────────────────────────────────────────────────┐
│ Qdrant                                                           │
│   Collection: memory_text                                        │
│   Payload: { content, contents, metadata, tenant_id }           │
└─────────────────────────────────────────────────────────────────┘
```

### 3.3 关键修复记录

| 问题 | 根因 | 修复 | 影响 |
|------|------|------|------|
| **向量全回退 hash_embed** | dim=2048 超出模型最大维度 | dim 2048→1536 | 搜索效果恢复 |
| tenant_id 为空 | /write 端点未注入 | 服务端注入 Header | 租户隔离生效 |
| content 字段为空 | Qdrant payload 缺失 | 新增 payload["content"] | 调试可见 |

**dim 问题详解**：

```python
# embedding_adapter.py 中的逻辑
payload = {"model": model_name, "input": text}
if dim and dim > 0:
    payload["dimensions"] = dim  # 传入 2048

# OpenRouter 收到 dimensions=2048 后返回空数据
# 因为 text-embedding-3-small 最大只支持 1536 维
# 空数据触发 fallback 到 _hash_embed()（稀疏向量）
```

---

## 4. 图结构设计

### 4.1 节点类型

| 节点类型 | Label | kind | 数量 (conv-26) | 说明 |
|----------|-------|------|----------------|------|
| Speaker Entity | Entity | semantic | 2 | 说话人 (Caroline, Melanie) |
| Fact | Entity | semantic | 598 | 抽取的长期事实 |
| Summary | Entity | semantic | 1 | 会话全局摘要 |
| Event | Entity | episodic | ~589 | 原始对话 turns |

### 4.2 边类型

| 边类型 | 语义 | 数量 (conv-26) |
|--------|------|----------------|
| REFERENCES | Fact → Event (溯源) | 623 |
| SAID_BY | Fact → Speaker (谁说的) | 198 |

### 4.3 图结构示意

```
                    ┌──────────────────┐
                    │     Summary      │
                    │  (全局会话摘要)   │
                    │  fact_type:      │
                    │    summary       │
                    └────────┬─────────┘
                             │ REFERENCES (多个 Event)
                             ▼
┌──────────────────┐  ┌──────────────────┐  ┌──────────────────┐
│  Entity:Speaker  │◄─│       Fact       │─►│      Event       │
│    (Caroline)    │  │   (semantic)     │  │   (episodic)     │
│                  │  │                  │  │                  │
│ entity_type:     │  │ fact_type: fact  │  │ text: "I went    │
│   person         │  │ statement: "..." │  │   to the LGBTQ   │
│ entity_name:     │  │ importance: 0.6  │  │   support..."    │
│   Caroline       │  │ source_turn_ids: │  │ dia_id: D1:3     │
└──────────────────┘  │   ["D1:3"]       │  └──────────────────┘
         ▲            └──────────────────┘           ▲
         │    SAID_BY         │   REFERENCES         │
         └────────────────────┴──────────────────────┘
```

### 4.4 Fact 节点 Schema

```json
{
  "kind": "semantic",
  "modality": "text",
  "contents": ["Caroline is researching adoption agencies..."],
  "metadata": {
    "memory_domain": "dialog",
    "source": "locomo_text_pipeline",
    "fact_type": "fact",           // fact | preference | task | rule | summary
    "status": "n/a",
    "scope": "permanent",
    "importance": 0.6,             // float: 0.0-1.0
    "source_sample_id": "conv-26",
    "source_turn_ids": ["D2:8", "D2:10"],  // 关键：用于 Evidence 命中计算
    "user_id": ["locomo_user_conv-26"],
    "tenant_id": "locomo_bench",
    "provenance": {
      "source": "llm_extraction",
      "model_version": "google/gemini-2.5-flash-lite",
      "confidence": 0.9
    }
  }
}
```

---

## 5. Benchmark 结果

### 5.1 版本演进对比

| 版本 | Evidence 命中 | 有效回答 | 信息不足 | 关键变更 |
|------|---------------|----------|----------|----------|
| v3 基线 | 30.6% | 43.3% | 56.7% | 初始版本 |
| v7 | 32.0% | 65.0% | 35.0% | QA Prompt 优化 |
| v10 | 32.0% | 60.0% | 40.0% | embedding 问题 |
| **v11** | **48.0%** | **70.0%** | **30.0%** | **embedding 修复** |

### 5.2 V11 详细指标

```
总查询数: 20
检索成功: 20/20 (100.0%)
Evidence 命中: 12/25 (48.0%)
有效回答: 14/20 (70.0%)
信息不足回答: 6/20 (30.0%)

Fact 诊断信息:
  检索到 Fact: 600 条
  检索到 Event: 0 条
  Fact 派生命中: 12/25 (48.0%)
  Fact 类型分布: {fact: 326, preference: 145, task: 67, summary: 37, rule: 25}
  Evidence 来源: {fact_search: 600}
```

### 5.3 关键发现

1. **Summary 被有效利用**：37 次出现在检索结果中（fact_type 分布）
2. **Fact 派生命中 = Evidence 命中**：所有命中都来自 Fact 的 source_turn_ids 回溯
3. **Event 直接检索为 0**：当前流程主要靠 Fact → Event 回溯
4. **Embedding 修复效果显著**：命中率 +16%，有效回答 +10%

### 5.4 API 使用分布

| API 组合 | 次数 | 适用场景 |
|----------|------|----------|
| search_facts + trace_references + search_events | 100% | 所有查询 |
| + entity_event_anchor | 50% | "What did X do..." |
| + timeline_summary | 33% | "When did..." |
| + speech_search | 5% | 关键词匹配 |

### 5.5 J-Score 竞品对比（2025-12-08）

基于 50 个问题的小样本测试，启用 LLM Judge（openai/gpt-4o-mini）评分：

| 系统 | L1 Single | L3 Multi | L2 Temporal | Overall | 备注 |
|------|-----------|----------|-------------|---------|------|
| **V11 Fact Pipeline** | **20.0** | **0.0** | **7.8** | **19.1** | conv-26, 50 queries |
| MOYAN (旧版) | 78.1 | 72.7 | 67.8 | 76.4 | 原始对话, 1986 queries |
| Zep | 74.1 | 66.0 | 52.0 | 64.0 | |
| Mem0 | 67.1 | 51.1 | 55.5 | 57.9 | |
| Mem0g | 65.7 | 47.2 | 58.1 | 57.0 | |
| OpenAI Memory | 63.8 | 42.9 | 46.0 | 50.9 | |
| LangMem | 62.2 | 47.9 | 48.0 | 52.7 | |
| MemGPT | 48.0 | 40.0 | 44.0 | 44.0 | |

**关键发现**：

1. **V11 分数显著低于旧版 MOYAN**（-75%）
2. **根本原因**：
   - 旧版 MOYAN 检索**原始对话 Event**，保留完整上下文（精确日期、具体细节）
   - V11 只检索 **LLM 抽取的 Fact**，丢失了精确信息
3. **典型失分场景**：
   - "When did X happen?" 类问题需要精确日期
   - Fact 抽取时只保留了模糊描述，Judge 评 0 分
4. **解决方案**：
   - **方案 A**：同时导入原始 Event（推荐）
   - **方案 B**：改进 Fact 抽取，保留更多时间细节

**测试配置**：
```bash
python benchmark/scripts/run_benchmark_with_audit.py \
  --queries benchmark/datasets/converted/text_fact_pipeline/full_import/queries_conv26.jsonl \
  --count 50 --enable-judge \
  --output-dir benchmark/outputs/conv26_v11_jscore
```

---

## 6. 修复记录

### 6.1 P0: Embedding 维度不匹配（关键修复）

**问题表现**：
- 所有向量都是稀疏的（非零值 < 25/2048）
- 搜索结果随机，语义匹配完全失效
- Summary 搜索不到

**排查过程**：
```python
# 测试 1: 直接调用 OpenRouter API
resp = client.embeddings.create(model='openai/text-embedding-3-small', input='test')
# 结果: 1536/1536 非零 ✓

# 测试 2: 带 dimensions=2048 参数
resp = client.embeddings.create(..., dimensions=2048)
# 结果: "No embedding data received" ✗

# 测试 3: 带 dimensions=1536 参数
resp = client.embeddings.create(..., dimensions=1536)
# 结果: 1536/1536 非零 ✓
```

**根因**：
- 配置 `dim: 2048`
- `embedding_adapter.py` 将 dim 作为 `dimensions` 参数传给 API
- `text-embedding-3-small` 最大只支持 1536 维
- OpenRouter 收到 2048 后返回空数据
- 空数据触发 fallback 到 `_hash_embed()`

**修复**：
```yaml
# modules/memory/config/memory.config.yaml
embedding:
  dim: 1536  # 从 2048 改为模型原生维度
```

### 6.2 P0: tenant_id 未注入

**问题**：Qdrant payload 中 tenant_id 为 None

**修复**：服务端 `/write` 端点从 HTTP Header 读取并注入
```python
# modules/memory/api/server.py
tenant_id = request.headers.get("X-Tenant-ID", "default")
for entry in entries:
    entry.setdefault("metadata", {})["tenant_id"] = tenant_id
```

### 6.3 P0: content 字段为空

**问题**：Qdrant payload 中 content 字段不存在，调试困难

**修复**：写入时添加 content 字段
```python
# modules/memory/infra/qdrant_store.py
payload["content"] = entry.get("contents", [""])[0]
```

### 6.4 P2: 评测策略优化

**新增 Fact 诊断指标**：
- `fact_count`：检索到的 Fact 数量
- `event_count`：检索到的 Event 数量
- `fact_derived_hits`：Fact 的 source_turn_ids 命中数
- `fact_types`：Fact 类型分布
- `fact_sources`：Evidence 来源分布

**修改文件**：
- `benchmark/adapters/moyan_memory_qa_adapter.py`：answer() 返回 evidence_details
- `benchmark/scripts/run_benchmark_with_audit.py`：audit_retrieval() 计算诊断指标

---

## 7. 深度排查结论（2025-12-07）

### 7.1 Rerank 测试结论

**测试配置**：
- search topk=64 → LLM rerank → 取 top12 喂 QA
- rerank_pool_size=30（LLM 看 30 个候选）

**测试结果**：

| 版本 | 配置 | Evidence 命中 | 有效回答 |
|------|------|---------------|----------|
| V11 | 无 rerank, topk=30 | **48.0%** | 70% |
| V12 | rerank pool=12 → 12 | 32.0% | 70% |
| V13 | rerank pool=30 → 12 | 32.0% | 70% |

**结论**：**LLM rerank 降低了 Evidence 命中率**（48% → 32%）。原因是 LLM 的相关性判断不准确，把原本排在前面的正确 evidence 打了低分。

**当前状态**：rerank 已禁用，保持 V11 配置。

### 7.2 P1: 图边查询问题

**排查结果**：expand_graph **工作正常**

```python
# 测试 expand_neighbors
result = await store.expand_neighbors(seed_ids=[test_id], max_hops=1)
# 结果: {'neighbors': {test_id: [
#   {'to': 'speaker_uuid', 'rel': 'SAID_BY', 'weight': 1.0},
#   {'to': 'event_uuid', 'rel': 'REFERENCES', 'weight': 1.0},
# ]}}
```

**限制**：neighbors 返回的是 UUID，不能直接映射到 benchmark 的 dia_id 格式（如 `conv-26_D18_3`）。

### 7.3 P2: Event 直接检索为 0

**排查结果**：**预期行为**

```python
# Qdrant 数据分布
{'semantic': 601}  # 只有 Fact，没有 episodic
```

**原因**：当前 pipeline 只导入了 Fact（semantic），没有导入原始 Event（episodic）。

### 7.4 根本瓶颈：Fact 抽取覆盖率不足

**未命中 Evidence 分析**：

| Query | Missing Evidence | 最近候选 |
|-------|------------------|----------|
| conv-26_q6 | D2_7 | D2_5 (相邻) |
| conv-26_q70 | D15_13 | D15_9 (相邻) |
| conv-26_q26 | D7_8 | D7_11 (相邻) |
| conv-26_q7 | D3_13, D2_14 | D8_25 (不相关) |

**结论**：未命中的 Evidence 是因为正确的 turn_id 不在任何 Fact 的 `source_turn_ids` 中。这是 **Fact 抽取覆盖率** 问题，而非检索策略问题。

### 7.5 当前最优配置

| 配置项 | 值 | 说明 |
|--------|------|------|
| topk | 30 | 增加到 50 无效果提升 |
| rerank | 禁用 | LLM rerank 降低命中率 |
| expand_graph | True | 工作正常但帮助有限 |
| embedding.dim | 1536 | 必须匹配模型原生维度 |

---

## 8. 下一步优化方向

### 8.1 P0: 改进 Fact 抽取覆盖率（根本问题）

**问题**：LLM 抽取时没有正确关联所有相关的 turn_id。

**优化方案**：
1. **优化抽取 Prompt**：
   - 强调"每个事实必须关联所有提及该事实的 turn_id"
   - 增加示例展示多 turn_id 关联
2. **二次验证**：
   - 抽取后用 LLM 验证 source_turn_ids 完整性
   - 对高重要性 Fact 进行人工抽查
3. **细粒度抽取**：
   - 每个 session 单独抽取，避免信息丢失
   - 增加"细节类"Fact 的抽取（具体时间、地点、名字等）

### 8.2 P1: 导入原始 Event（可选）

**方案**：将原始对话 Event 也导入 Qdrant（episodic 类型）

**优点**：
- Event 直接检索可用
- 不依赖 Fact 的 source_turn_ids

**缺点**：
- 数据量增加（~589 Event vs 598 Fact）
- 可能引入噪声

### 8.3 P2: 使用专业 Reranker

**方案**：使用 cross-encoder 模型替代 LLM rerank

**候选模型**：
- `BAAI/bge-reranker-large`
- `cross-encoder/ms-marco-MiniLM-L-6-v2`

**优点**：
- 专门为 rerank 任务训练
- 比 LLM 更稳定、更快

### 8.4 P3: 扩展测试范围

**当前**：只测试 conv-26（1 sample, 20 queries）

**目标**：扩展到全部 10 samples，验证泛化性

---

## 9. 已完成优化项

| 优化项 | 状态 | 结果 |
|--------|------|------|
| Embedding 维度修复 | ✅ 完成 | Evidence 32%→48% |
| Session Summary | ✅ 完成 | 37 次出现在检索结果中 |
| Fact 诊断指标 | ✅ 完成 | 支持 fact_type 分布分析 |
| expand_graph 排查 | ✅ 完成 | 工作正常 |
| Event 检索排查 | ✅ 完成 | 无 episodic 数据 |
| LLM Rerank 测试 | ✅ 完成 | 降低效果，已禁用 |

---

## 10. 文件清单

### 10.1 脚本文件

| 文件 | 作用 |
|------|------|
| `locomo_fact_extractor.py` | LLM 事实抽取 |
| `locomo_fact_to_graph.py` | 图结构映射 (entries + links) |
| `supplement_speaker_graph.py` | 补充 Speaker Entity + STATED_BY |
| `generate_session_summary.py` | LLM 生成 Session Summary |
| `prepare_full_import.py` | 整合所有数据准备导入 |
| `import_locomo_facts.py` | HTTP 写入数据库 |
| `schema.py` | FactItem 数据结构定义 |

### 10.2 数据文件

```
benchmark/datasets/converted/text_fact_pipeline/
├── v2_full_batch/                    # 全量抽取结果
│   ├── facts_raw.jsonl               # 原始抽取
│   ├── fact_entries_v2.jsonl         # Fact 节点
│   ├── speaker_entities.jsonl        # Speaker Entity
│   └── fact_links.jsonl              # 边
│
├── full_import/                      # conv-26 完整导入数据
│   ├── all_entries.jsonl             # 601 节点
│   ├── all_links.jsonl               # 821 边
│   ├── queries_conv26.jsonl          # 1986 QA 查询
│   └── session_summary.json          # Session Summary
│
└── conv-26/                          # conv-26 中间数据
    ├── facts_conv26.jsonl
    └── session_summary.json
```

### 10.3 测试结果

```
benchmark/outputs/
├── conv26_v11_embedding_fixed/       # V11 最新结果
│   ├── benchmark_results.json
│   └── summary.csv
│
└── conv26_fact_test_v*/              # 历史版本
```

---

## 11. 使用命令

### 快速验证流程 (conv-26)

```bash
# 1. 启动 Memory API
NO_PROXY=localhost,127.0.0.1 uvicorn modules.memory.api.server:app --port 8000

# 2. 重置数据库
curl -X DELETE http://localhost:6333/collections/memory_text
docker exec neo4j cypher-shell -u neo4j -p <password> "MATCH (n) DETACH DELETE n"

# 3. 导入数据
NO_PROXY=localhost,127.0.0.1 python benchmark/text_pipeline_locomo/import_locomo_facts.py \
  --entries benchmark/datasets/converted/text_fact_pipeline/full_import/all_entries.jsonl \
  --links benchmark/datasets/converted/text_fact_pipeline/full_import/all_links.jsonl \
  --tenant locomo_bench

# 4. 运行 Benchmark
NO_PROXY=localhost,127.0.0.1 python benchmark/scripts/run_benchmark_with_audit.py \
  --queries benchmark/datasets/converted/text_fact_pipeline/full_import/queries_conv26.jsonl \
  --count 20 \
  --output-dir benchmark/outputs/conv26_v11_embedding_fixed
```

### 完整流程 (从头抽取)

```bash
# 1. 事实抽取
PYTHONPATH=. python -m benchmark.text_pipeline_locomo.locomo_fact_extractor \
  --input benchmark/datasets/raw/locomo/dataset/locomo10.json \
  --output benchmark/datasets/converted/text_fact_pipeline/v2_full_batch/facts_raw.jsonl

# 2. 图结构映射
PYTHONPATH=. python -m benchmark.text_pipeline_locomo.locomo_fact_to_graph \
  --facts benchmark/datasets/converted/text_fact_pipeline/v2_full_batch/facts_raw.jsonl \
  --events benchmark/datasets/converted/unified/events_unified.jsonl \
  --output-dir benchmark/datasets/converted/text_fact_pipeline/v2_full_batch

# 3. 补充 Speaker Entity + STATED_BY
PYTHONPATH=. python benchmark/text_pipeline_locomo/supplement_speaker_graph.py

# 4. 生成 Session Summary
PYTHONPATH=. python benchmark/text_pipeline_locomo/generate_session_summary.py \
  --sample conv-26

# 5. 准备完整导入数据
PYTHONPATH=. python benchmark/text_pipeline_locomo/prepare_full_import.py

# 6. 导入 + 测试 (同上)
```

---

## 12. 版本历史

| 版本 | 日期 | 变更 | Evidence | 有效回答 |
|------|------|------|----------|----------|
| v1 | 2025-12-07 | 初版，15条限制 | 0% | 30% |
| v2 | 2025-12-07 | 分批抽取 2576 facts | 24% | 30% |
| v3 | 2025-12-07 | Evidence 追溯修复 | 30.6% | 43.3% |
| v7 | 2025-12-07 | QA Prompt 优化 | 32% | 65% |
| v10 | 2025-12-07 | 全数据导入（embedding 问题） | 32% | 60% |
| **v11** | 2025-12-07 | **Embedding 修复 + Summary** | **48%** | **70%** |
