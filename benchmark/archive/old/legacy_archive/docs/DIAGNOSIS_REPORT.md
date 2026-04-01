# MOYAN Benchmark 系统问题诊断报告

**诊断时间**: 2024-12-07  
**诊断人**: Droid  
**版本**: feat/text-memory-fusion

---

## 执行摘要

当前 Benchmark 系统存在 **三个层面的严重问题**，导致评测结果完全不可信：

1. **数据层**: 存在三套互不兼容的 ID 系统，检索无法命中
2. **Adapter 层**: 当检索返回空时，系统生成"信息不足"的答案，但这被错误地视为"正确回答"
3. **评分层**: LLM Judge 对"信息不足"的回答给出满分，评分逻辑有缺陷

**当前 Benchmark 结果 (J-Score 9.775/10) 完全虚假，不反映系统真实能力。**

---

## 问题一：数据 ID 系统混乱 (根因)

### 现状

系统中存在 **三套完全不同的 ID 格式**：

| 数据源 | ID 格式 | 示例 | 数量 |
|--------|---------|------|------|
| `locomo/events.jsonl` | 16位哈希 | `40b213b3de453a78` | 5,882 |
| `locomo_graph/events.jsonl` | 可读格式 | `sample_0_session_1_D1_1` | 6,154 |
| `locomo/queries.jsonl` 的 evidence_ids | 16位哈希 | `496625aa4e9b5d74` | - |
| `locomo_graph/queries.jsonl` 的 evidence_ids | **空数组** | `[]` | - |

### Neo4j 数据库现状

```
总节点数: 35,543

节点 ID 格式分布:
  - sample_* 格式 (locomo_graph): 6,154
  - UUID 格式 (36位): 23,489
  - person:* 格式: 18
  - 16位哈希格式 (locomo): 5,882

边类型分布:
  - SAID_BY: 11,764
  - OCCURS_AT: 5,882
  - TEMPORAL_NEXT: 5,610
```

### 问题分析

1. **ID 不匹配**: `locomo/queries.jsonl` 的 evidence_ids 使用 16位哈希格式，但如果导入的是 `locomo_graph/events.jsonl`，则 Neo4j 中的节点 ID 是 `sample_*` 格式，**永远无法匹配**。

2. **数据库被污染**: Neo4j 中同时存在多种格式的数据，可能来自多次不同的导入操作，造成数据混乱。

3. **`locomo_graph/queries.jsonl` 的 evidence_ids 为空**: 转换脚本生成了新的事件 ID 格式，但没有同步更新 queries 中的 evidence_ids。

### 影响

- 向量检索可能返回结果，但 evidence_ids 无法与之关联
- 图扩展查询返回空（因为 ID 格式不匹配）
- **98% 的查询检索到 0 条候选**

---

## 问题二：Adapter "信息不足"逻辑缺陷

### 现状

`moyan_memory_qa_adapter.py` 中有如下逻辑：

```python
# 当检索返回空时
user_prompt = (
    f"Question: {query.text}\n\n"
    "No evidence was retrieved from memory. "
    "Answer with a short sentence explaining that there is insufficient information."
)
```

### 问题分析

当检索返回 0 条结果时，系统主动让 QA LLM 生成 "There is insufficient information..." 的回答。

**这个设计本身有一定合理性**（避免幻觉），但问题在于：

1. **这不是"回答了问题"**: 系统实际上是在承认失败，而不是在回答问题
2. **`has_answer` 指标被错误计算**: 当前逻辑将其计为 `1.0`（已回答），但实际上应该是 `0.0`（未能回答）
3. **掩盖了检索失败**: 用户看到 100% 的 `has_answer`，误以为系统工作正常

### 影响

- `has_answer: 1.0` (100%) 是假象
- 无法区分"正确回答"和"承认不知道"
- 掩盖了检索层的根本问题

---

## 问题三：LLM Judge 评分逻辑缺陷

### 现状

`llm_judge.py` 的评分 Prompt：

```python
JUDGE_USER_TEMPLATE = """
## 检索到的证据/Context
{evidence}

## 系统生成的答案
{answer}
...
"""
```

当 `evidence = "(无检索证据)"`，`answer = "There is insufficient information..."` 时：

```json
{
  "j_factuality": 10.0,    // "答案忠实于证据（空）"
  "j_completeness": 10.0,  // "完整回答了问题（说不知道）"
  "j_temporality": 10.0,   // "N/A"
  "j_reasoning": 10.0,     // "N/A"
  "j_overall": 10.0,
  "explanation": "系统正确地指出没有足够的信息..."
}
```

### 问题分析

LLM Judge 的评分标准 Prompt 存在缺陷：

1. **"忠实于证据"被错误解读**: 当没有证据时，说"信息不足"被认为是"忠实于（空的）证据"
2. **缺少"召回成功"维度**: 评分体系没有惩罚"完全没有检索到相关信息"的情况
3. **N/A 默认给 10 分**: 当问题"不涉及时序/推理"时，直接给 10 分，而不是从评分中排除

### 影响

- **J-Score 9.775/10 是完全虚假的**
- 50 个查询中 44 个得到满分 10，但实际上 49 个查询检索到 0 条结果
- 评分系统无法区分"正确回答"和"承认无知"

---

## 问题四：数据链路断裂

### 完整数据链路应该是

```
原始数据 (locomo10.json)
    ↓ 转换脚本
events.jsonl + queries.jsonl (ID 必须一致)
    ↓ 导入脚本
Qdrant (向量) + Neo4j (图谱)
    ↓ 检索
/search API (向量 + 图扩展)
    ↓ 评测
Benchmark Runner → LLM Judge
```

### 当前断裂点

```
locomo/events.jsonl (16位哈希 ID)
    ├── 对应 locomo/queries.jsonl (evidence_ids 匹配)
    └── 但没有 prev_event/timeslice 字段 → 无法建立图谱边

locomo_graph/events.jsonl (sample_* ID)
    ├── 有 prev_event/timeslice 字段 → 可以建立图谱边
    └── 但 locomo_graph/queries.jsonl 的 evidence_ids 是空的！

结论：两套数据各有缺陷，无法形成完整链路
```

---

## 修复计划

### Phase 1: 数据层修复 (P0 - 紧急)

**目标**: 建立统一的、端到端一致的数据格式

#### 1.1 清空并重建 Neo4j/Qdrant

```bash
# 清空 Neo4j
MATCH (n) DETACH DELETE n

# 清空 Qdrant collection
curl -X DELETE http://localhost:6333/collections/memory_text
```

#### 1.2 重写转换脚本 `convert_locomo_unified.py`

**要求**：
- 输入：`locomo10.json`
- 输出：`events_unified.jsonl` + `queries_unified.jsonl`
- **ID 格式必须一致**：建议使用可读格式 `conv-{sample_id}_D{dialogue}_T{turn}`
- events 必须包含 `prev_event`、`timeslice` 字段（用于建立图谱边）
- queries 的 `evidence_ids` 必须与 events 的 ID 匹配

#### 1.3 单一导入脚本 `import_locomo_unified.py`

**要求**：
- 使用 `/write` API（支持 links 参数）
- 同时写入 Qdrant 和 Neo4j
- 统一 `tenant_id`
- 输出统计信息（节点数、边数、边类型分布）

### Phase 2: Adapter 层修复 (P0 - 紧急)

#### 2.1 修改 `has_answer` 逻辑

```python
# moyan_memory_qa_adapter.py

# 当检索返回空时
if not evidence:
    return {
        "answer": "Unable to answer due to lack of relevant information.",
        "has_answer": 0.0,  # 而不是 1.0
        "retrieval_failed": True,
    }
```

#### 2.2 添加 `retrieval_success` 指标

```python
metrics = {
    "has_answer": 1.0 if answer else 0.0,
    "retrieval_success": 1.0 if len(candidates) > 0 else 0.0,
    "candidates_count": len(candidates),
}
```

### Phase 3: Judge 层修复 (P1 - 重要)

#### 3.1 修改评分 Prompt

```python
JUDGE_SYSTEM_PROMPT = """
...
重要规则：
1. 如果系统回答"信息不足"或"无法回答"，且问题确实有正确答案，则所有维度评 0 分
2. J-Completeness 必须考虑是否真正回答了问题，而不是是否"完整地说明了不知道"
3. 只有当检索到相关证据并据此回答时，才可能获得高分
...
"""
```

#### 3.2 添加 `j_retrieval` 维度

```python
@dataclass
class JudgeScore:
    j_factuality: float
    j_completeness: float
    j_temporality: float
    j_reasoning: float
    j_retrieval: float     # 新增：检索成功率
    j_overall: float
```

### Phase 4: 验证流程 (P1)

#### 4.1 端到端验证脚本 `verify_e2e_pipeline.py`

```python
def verify_pipeline():
    # 1. 检查数据 ID 一致性
    events = load_events()
    queries = load_queries()
    
    for q in queries:
        for eid in q['evidence_ids']:
            assert eid in event_ids, f"Evidence {eid} not found in events"
    
    # 2. 检查 Neo4j 数据
    neo4j_ids = query_neo4j_ids()
    for eid in event_ids:
        assert eid in neo4j_ids, f"Event {eid} not in Neo4j"
    
    # 3. 检查图谱边
    edges = query_neo4j_edges()
    assert edges['TEMPORAL_NEXT'] > 0
    assert edges['SAID_BY'] > 0
    
    # 4. 测试检索
    for q in queries[:10]:
        result = search(q['text'])
        assert len(result) > 0, f"Query '{q['text']}' returned 0 results"
```

---

## 工作优先级

| 优先级 | 任务 | 预计时间 | 负责 |
|--------|------|----------|------|
| P0 | 1.1 清空数据库 | 5 min | - |
| P0 | 1.2 重写转换脚本 | 2 hours | - |
| P0 | 1.3 重写导入脚本 | 1 hour | - |
| P0 | 2.1 修改 has_answer 逻辑 | 30 min | - |
| P0 | 2.2 添加 retrieval_success 指标 | 30 min | - |
| P1 | 3.1 修改 Judge Prompt | 1 hour | - |
| P1 | 3.2 添加 j_retrieval 维度 | 30 min | - |
| P1 | 4.1 端到端验证脚本 | 1 hour | - |
| P2 | 文档更新 | 1 hour | - |

**总预计时间**: ~7-8 小时

---

## 附录：诊断数据

### Benchmark 输出统计

```
总查询数: 50
检索到 0 条候选: 49/50 (98%)
返回"信息不足": 49/50 (98%)

J-Score 分布:
  平均: 9.78
  满分(10): 44/50
  >= 9: 44/50
```

### 样例输出

```json
{
  "query_id": "conv-49_q105",
  "task": "L4",
  "retrieval": {
    "candidates": []  // 空！
  },
  "answer": {
    "answer": "There is insufficient information available...",
    "evidence": []  // 空！
  },
  "j_score": {
    "j_factuality": 10.0,
    "j_completeness": 10.0,
    "j_temporality": 10.0,
    "j_reasoning": 10.0,
    "j_overall": 10.0,
    "explanation": "系统正确地指出没有足够的信息..."  // 这是错误的评分逻辑！
  }
}
```

---

## 结论

当前 Benchmark 系统 **完全不可用**。需要从数据层开始彻底重构，建立端到端一致的数据链路，修复 Adapter 和 Judge 的评分逻辑，才能获得有意义的评测结果。

**在修复完成之前，任何 Benchmark 数据都不应被用于对外展示或决策。**
