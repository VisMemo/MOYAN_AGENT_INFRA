# LoCoMo 数据 → MOYAN 图结构转换说明

本文档说明 LoCoMo 原始对话数据如何一步步被转换为适合 MOYAN 记忆系统评测的时空图结构（TKG）。  
整体分为两层：

1. 对话 → LifeLog 事件流（graph‑friendly JSONL）；  
2. 事件流 → TKG 图结构（Neo4j / `/graph/v0/upsert`）。

---

## 1. LoCoMo 原始数据概览

LoCoMo 官方数据结构大致包含：

- `conversation.session_1`, `session_2`, ...  
  - 每个 `session_X` 是一串 turn：`{"speaker": "...", "text": "...", ...}`；  
  - 对应的时间字段通常在 `session_X_date_time` 中。
- `qa` / `queries`：  
  - 每条包括 `question`、`answer`、`evidence`（如 `["D1:3"]` 表示第 1 个对话、第 3 句）、`category` 等。

这些都是**纯文本对话**（包括大量关于 TV 剧/电影的谈话），没有真正的视频文件。  
我们当前的 LoCoMo 转换仅基于文本和元数据构建事件流与图结构。

---

## 2. 第一步：对话 → LifeLog 事件流（events.jsonl / queries.jsonl）

脚本：`benchmark/scripts/convert_locomo_to_graph.py`  
输出：`events.jsonl` + `queries.jsonl`，用于：

- 作为统一的 LifeLog 事件流喂给 Qdrant 做向量检索；
- 为后续 Neo4j 图谱构建提供 TimeSlice/Event/Speaker 骨架。

### 2.1 Session → TimeSlice

对 LoCoMo 中每条样本（一个完整对话）：

- 找出 `conversation` 中所有 `session_X` 键；
- 按 `session_X` 中的编号排序；
- 对每个 session 生成一个 TimeSlice 记录：

```json
{
  "kind": "timeslice",
  "id": "sample_0_session_1_ts",
  "tenant_id": "locomo_bench",
  "start_at": 1683525360.0,
  "end_at": 1683526440.0,
  "label": "sample_0_session_1",
  "user_id": "locomo_user"
}
```

时间处理策略：

- 优先使用 `session_X_date_time` 解析为绝对时间（`ts_unix` + ISO）；  
- 若缺失或解析失败，则以 `base_ts + rec_idx * 100_000 + session_num * 3600` 为 fallback，保证不同样本/会话在全局时间轴上有序；
- 会话内部每个 turn 以固定步长（默认 `step=60` 秒）推进。

### 2.2 Turn → Event

每个 turn 被转换为一个 Event 记录（仍存储在 `events.jsonl` 中）：

```json
{
  "kind": "event",
  "id": "sample_0_session_1_D1_3",
  "tenant_id": "locomo_bench",
  "type": "EVENT",
  "text": "I went to a LGBTQ support group yesterday and it was so powerful.",
  "t_abs_start": "2023-05-08T13:58:00",
  "t_abs_start_unix": 1683525480.0,
  "user_id": "locomo_user",
  "participants": ["Caroline"],
  "timeslice": "sample_0_session_1_ts",
  "prev_event": "sample_0_session_1_D1_2",
  "timestamp": 1683525480.0
}
```

关键点：

- `id` 中保留了原始 LoCoMo 的 `dia_id`（如 `D1:3`），经过安全处理后嵌入 `sample_{idx}_session_{k}_{dia_id}`，便于 evidence 对齐；
- `participants` 只包含 turn 的 `speaker`，后续会用作人物节点；
- `timeslice` 指向上面生成的 TimeSlice；
- `prev_event` 串联会话内的事件序列，为构建 `TEMPORAL_NEXT` 提供线索；
- `timestamp` 字段专门为 Qdrant 检索层准备，统一使用数值时间戳。

### 2.3 QA → Query

每个 LoCoMo 问题被标准化为 Query 模型（用于统一评测 API）：

```json
{
  "id": "sample_0_q_3",
  "text": "What did Caroline research?",
  "task": "L1",
  "metadata": {
    "ground_truth": "Adoption agencies",
    "evidence": ["D2:8"],
    "category": 1
  },
  "source": "locomo",
  "filters": {
    "tenant_id": "locomo_bench",
    "user_id": ["locomo_user"]
  }
}
```

说明：

- `task` 初版使用简单启发式（如问题中是否包含 “When”）区分 L1/L2，后续可由更精细的 mapping/人工标注替换；
- `metadata.ground_truth` / `metadata.evidence` 保留原始标注，用于离线指标与 LLM Judge；
- `filters` 在检索阶段限制到单一 `tenant_id` / `user_id`，避免跨样本污染。

> 经过这一层，LoCoMo 对话已经被统一投影为“LifeLog 风格”的 `TimeSlice + Event + Query` 数据流，并且与我们内部其他基准（LongMemEval / LifeLog‑Bench）共享同一 Schema。

---

## 3. 第二步：事件流 → TKG 图结构（/graph/v0/upsert）

脚本：`benchmark/scripts/ingest_locomo_to_moyan.py`  
目的：基于 LoCoMo 对话构建一个**时空知识图谱骨架**，包含：

- 人物实体（Entity）  
- 事件节点（Event）  
- 会话时间片（TimeSlice）  
- 三类核心关系：`PARTICIPATED_IN` / `CONTAINS` / `TEMPORAL_NEXT`

### 3.1 节点建模

在 `build_batches()` 中，我们从原始 LoCoMo jsonl 构建三类节点：

1. **Entity（人物）**

   ```json
   {
     "id": "Caroline",
     "tenant_id": "locomo_bench",
     "type": "PERSON",
     "manual_name": "Caroline"
   }
   ```

   - 每个 `speaker` → 一个 PERSON 实体；
   - 当前未做身份统一（Identity Registry），所有名字按字面区分。

2. **Event（事件）**

   ```json
   {
     "id": "dialog_26_evt_3",
     "tenant_id": "locomo_bench",
     "type": "EVENT",
     "t_abs_start": "2023-05-08T13:58:00",
     "t_abs_start_unix": 1683525480,
     "text": "I went to a LGBTQ support group yesterday and it was so powerful.",
     "user_id": "locomo_user"
   }
   ```

   - 每个 turn → 一个 Event；  
   - 使用 `_coalesce_ts()` 统一生成数值时间戳 `t_abs_start_unix`（优先用原始 timestamp，缺失时按顺序补齐）。

3. **TimeSlice（会话时间片）**

   ```json
   {
     "id": "dialog_26_ts",
     "tenant_id": "locomo_bench",
     "start_at": 1683525360,
     "end_at": 1683526440,
     "type": "SESSION",
     "label": "dialog_26"
   }
   ```

   - 每个 dialogue 对象（整段对话） → 一个 SESSION 级 TimeSlice；
   - 用于对事件做时间范围聚合和健康检查。

### 3.2 关系建模（Edges）

在同一个 `build_batches()` 中，构建三类核心边：

1. **人物参与事件：`PARTICIPATED_IN`**

   ```json
   {
     "subject": "Caroline",
     "predicate": "PARTICIPATED_IN",
     "object": "dialog_26_evt_3",
     "tenant_id": "locomo_bench",
     "weight": 1.0
   }
   ```

   - 连接 `(:Entity {id=speaker})` → `(:Event)`；
   - 支撑“某人参与过哪些事件”、“聚会上我有没有和某人说话”等查询。

2. **TimeSlice 包含事件：`CONTAINS`**

   ```json
   {
     "subject": "dialog_26_ts",
     "predicate": "CONTAINS",
     "object": "dialog_26_evt_3",
     "tenant_id": "locomo_bench",
     "weight": 1.0
   }
   ```

   - 连接 `(:TimeSlice)` → `(:Event)`；
   - 支撑“特定时间窗内发生了什么”、“完全没出门的那天有哪些事件”等聚合场景。

3. **事件时序链：`TEMPORAL_NEXT`**

   ```json
   {
     "subject": "dialog_26_evt_2",
     "predicate": "TEMPORAL_NEXT",
     "object": "dialog_26_evt_3",
     "tenant_id": "locomo_bench",
     "weight": 1.0
   }
   ```

   - 在同一对话内，把相邻 turn 按时间顺序连成链表；
   - 支撑 “回家后做的第一件事是什么”、“之后发生了什么” 这一类 L2/L3 时序推理。

### 3.3 写入 GraphUpsert API

构造好的节点/边被聚合成一个 batch：

```json
{
  "entities": [...],
  "events": [...],
  "timeslices": [...],
  "edges": [...]
}
```

由 `post_batch()` 通过 HTTP 调用：

```bash
POST {api_base}/graph/v0/upsert
Content-Type: application/json
Authorization: Bearer <token>
```

服务端将其解析为 `GraphUpsertRequest`（见 `modules/memory/contracts/graph_models.py`），并在 Neo4j 中 MERGE 对应节点与边。

### 3.4 图谱健康检查

脚本：`benchmark/scripts/check_locomo_graph_health.py`

- 统计节点/边数量：

  ```cypher
  MATCH (n:Entity {tenant_id:$tenant}) RETURN count(n)
  MATCH (n:Event  {tenant_id:$tenant}) RETURN count(n)
  MATCH (n:TimeSlice {tenant_id:$tenant}) RETURN count(n)
  MATCH (:Entity {tenant_id:$tenant})-[r:PARTICIPATED_IN]->(:Event {tenant_id:$tenant}) RETURN count(r)
  MATCH (:Event {tenant_id:$tenant})-[r:TEMPORAL_NEXT]->(:Event {tenant_id:$tenant}) RETURN count(r)
  MATCH (:TimeSlice {tenant_id:$tenant})-[r:CONTAINS]->(:Event {tenant_id:$tenant}) RETURN count(r)
  ```

- 抽样检查 `TEMPORAL_NEXT` 出度，确认时间链无断裂/异常扇出：

  ```cypher
  MATCH (e:Event {tenant_id:$tenant})
  WITH e ORDER BY e.t_abs_start_unix ASC LIMIT $limit
  OPTIONAL MATCH (e)-[r:TEMPORAL_NEXT]->(n:Event {tenant_id:$tenant})
  RETURN e.id AS event_id, count(r) AS outgoing_next
  ```

---

## 4. 关于 “TV 数据” 的说明

LoCoMo 中大量问题涉及 TV 剧/电影，例如：

- “What fantasy TV series is Tim excited about?”  
- “Tim mention watching TV series”

在当前实现中：

- “TV 数据”仅以**自然语言对话内容**的形式存在于 `Event.text` 中；  
- 尚未引入真实视频轨道或 TV 节目片段对应的 `MediaSegment / UtteranceEvidence` 节点。

未来若要接入视频/多模态数据，Graph Schema 中已预留：

- `MediaSegment`：视频片段；  
- `UtteranceEvidence` / `Evidence`：ASR 文本与对齐信息；  
- 通过 `GraphEdge` 将这些片段与 Event/Entity/TimeSlice 关联，从而把“看 TV”扩展为真正的多模态记忆。

---

## 5. 总结

综上，当前 LoCoMo → 图结构的转换路径是：

```text
LoCoMo 原始对话 (conversation + qa)
    ↓  convert_locomo_to_graph.py
LifeLog 事件流 (timeslice + event + query JSONL)
    ↓  ingest_locomo_to_moyan.py + /graph/v0/upsert
TKG 图结构 (Entity/Event/TimeSlice + PARTICIPATED_IN / CONTAINS / TEMPORAL_NEXT)
```

这条路径保证：

- 不修改 LoCoMo 原有问答标注，只改变“上下文表示形式”；  
- 在同一 LoCoMo 题目上，我们可以对比：
  - 纯向量 RAG（只用 `Event.text` + embedding）；  
  - 图增强检索（利用 PARTICIPATED_IN / TEMPORAL_NEXT / CONTAINS）；  
  - 以及 “图 + LLM Planner/QA” 的系统级能力，从而在同一基准中显式展示 MOYAN 时空图谱的结构优势。

