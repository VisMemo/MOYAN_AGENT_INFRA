# 文本对话 TKG 管线（证据先行，事件为抽象语义）

本文描述“对话 → 证据 → 事件 → 知识 → 向量 → 检索”的文本管线设计，并与
`TKG-Graph-v1.0-Ultimate.md` 中的终极图谱 Schema 严格对齐，目标是**把“turn=event”改造为“turn=证据，event=抽象语义”**，同时兼容现有写入/检索代码路径：

- **证据层（Perception）按 turn 写入**：每一轮对话对应一组 UtteranceEvidence / MediaSegment / TimeSlice 等证据节点，保留原始文本/媒资与时间对齐。
- **事件层（Cognition）从 Session/话题段抽取 Event**：Event 表达承诺、决策、计划、事实陈述等高阶语义，不再把 turn 本身视作 Event；一个 Event 可覆盖多个 turn，反之亦可。
- **知识层（Knowledge/Fact）在事件之上聚合**：形成长期可检索的事实记忆，并通过证据层保持可回放的 provenance。
- **统一抽取**：事件与知识在一次 LLM 调用中同时产出（单次抽取全构建）。

---

## 1. 写入路径（对话 → 证据 → 事件 → 知识）

### 1.1 输入
- 输入：完整会话（turn 序列，可带媒资时间片），以及参与的说话人/代理（Agent/Person 实体）。

### 1.2 证据层：按 turn 写入 UtteranceEvidence

对每个对话 turn，我们在 **Perception / 证据层** 写入以下节点与边：

- 节点：
  - `UtteranceEvidence{raw_text, t_media_start/end, speaker_track_id?, asr_model_version}`
  - 如有媒资对齐：`MediaSegment{modality, recorded_at?, duration, has_physical_time, t_media_start/end}`
  - 时间锚点：`TimeSlice{time_range, granularity, parent?}`（可选，多粒度切片）

- 边（严格遵循终极图谱 Schema）：
  - `MediaSegment -[:CONTAINS]-> UtteranceEvidence`（可选）
  - `TimeSlice   -[:TEMPORALLY_CONTAINS]-> UtteranceEvidence`
  - `UtteranceEvidence -[:SPOKEN_BY]-> Entity(Person)`（说话人识别成功时）

> 说明：此处的 **turn 仅对应证据层节点（UtteranceEvidence 等）**，不再直接等同于 Event。
> Event 是在证据之上的抽象层，见下文 1.3。

#### 1.2.1 Session 是否作为节点保留？
- **Session 是处理单元，不是图节点**。图中保留的锚点是 `TimeSlice(kind=dialog_session)` 与 `MediaSegment(modality=text)`。
- **不建议**把整段 session 原文作为单一 Evidence 节点写入图（噪声大、回链粗糙、token 成本高）。
- 如果业务需要“会话级原文存档”，应放在图外的对象存储/审计系统中，仅保留引用（uri/id）即可。

### 1.3 事件层：从会话/话题段抽取 Event

在证据层稳定写入后，我们在 **Cognition / 实体事件层** 抽取 Event：

- 抽取单元：
  - 以 **整段会话（Session）或分段块（max_turns）** 为窗口，运行统一抽取器
    （`dialog_tkg_unified_extractor_v1`），一次输出 **events + knowledge**；
  - 为每个相对独立的抽象语义事件创建 `Event{Atomic/Process/Composite, t_media_*, t_abs_*?, scene, summary, desc}`。

- Event 与证据的关系：
  - `Event -[:SUPPORTED_BY]-> UtteranceEvidence`：
    - 每个 Event 由一组 UtteranceEvidence/MediaSegment 提供语义支撑；
    - 一个 Event 通常对应多个 turn；一个 turn 也可能支持多个 Event（多义话语）。
  - `Event -[:OCCURS_AT]-> TimeSlice/SpatioTemporalRegion`：
    - 使用相关 UtteranceEvidence 的时间范围，推导事件发生的时间切片；
  - `Event -[:INVOLVES]-> Entity(Person/Object/Agent)`：
    - 把事件与参与者实体（人、物、代理等）关联。

- Event 之间的时序/语义关系：
  - `Event -[:NEXT_EVENT]-> Event`：按照事件发生时间或语义顺序串联（**注意：这里的 NEXT_EVENT 是事件级，而非单纯 turn 顺序**）；
  - 可选：`Event -[:CAUSES/CAUSED_BY]-> Event`，用于显式标记因果关系（受置信度与 layer 约束）。

> 关键点：
> - **Event 不再是“每个 turn 一个”**，而是“从整段会话中抽取的高阶语义事件”；
> - turn 级别的信息全部落在 **证据层**（UtteranceEvidence/MediaSegment/TimeSlice），
>   事件层只承载抽象语义与参与者关系。

#### 1.3.1 事件输出强约束（必须满足）
每个 Event 必须携带证据对齐信息，作为治理与 TTL 的依据：
- `source_turn_ids`: 必填；为空视为 **unmapped**。
- `evidence_status`: `mapped | weak | unmapped`（强约束枚举）。
- `evidence_confidence`: 0~1（证据对齐置信度）。
- `event_confidence`: 0~1（事件本体置信度）。
- `evidence_count`: int（用于裁剪与治理）。

#### 1.3.2 证据对齐修复（当抽取器不可靠时）
当事件抽取器未能给出有效 `source_turn_ids` 时，必须进行对齐修复：
1) 使用事件 summary/desc 对 `UtteranceEvidence` 做向量相似度召回；
2) 取 top-K turn（建议 3~5），并优先选择最小连续区间；
3) 将事件标记为 `evidence_status=weak`，下游 TTL/权重降级；
4) 若仍无法对齐，事件视为 `unmapped`（可丢弃或短 TTL 冷存）。

#### 1.3.3 统一抽取输出 Schema（events + knowledge，唯一施工标准）
**输入给模型时必须显式提供“可选 turn_id 列表”**，模型只能从列表中选择：

允许的 turn_id 规范（任一格式均可）：
- `t3`（turn index）
- `D1:3` / `D1_3`（dialogue id）
- `3`（纯数字 turn index）

**统一输出 JSON 结构**（字段含义与约束如下）：

```json
{
  "events": [
    {
      "summary": "string, required, <= 200 chars",
      "desc": "string, optional, <= 600 chars",
      "event_type": "Atomic|Process|Composite",
      "event_confidence": 0.0,
      "evidence_status": "mapped|weak|unmapped",
      "evidence_confidence": 0.0,
      "source_turn_ids": ["D1:3", "D1:4"],
      "evidence_count": 2,
      "participants": ["Alice", "Bob"],
      "time_hint": "optional free text time hint or null",
      "topic_id": "optional short label"
    }
  ],
  "knowledge": [
    {
      "statement": "Concise statement (include ABSOLUTE dates when relevant)",
      "fact_type": "fact|preference|task|rule",
      "speaker": "ActualName|Both|Unknown",
      "importance": "low|medium|high",
      "status": "open|done|cancelled|n/a",
      "scope": "permanent|until_changed|temporary",
      "source_turn_ids": ["D1:3", "D1:4"],
      "mentions": ["Alice", "Bob"],
      "temporal_grounding": [
        {
          "text": "original time expression",
          "reference_time": "session date YYYY-MM-DD",
          "estimated": "calculated absolute date YYYY-MM-DD",
          "confidence": "high|medium|low"
        }
      ],
      "rationale": "Optional short rationale"
    }
  ]
}
```

**强约束规则（必须满足）**
- `summary` 必填；空串视为无效事件。
- `event_type` 必填（Atomic/Process/Composite 三选一）。
- `source_turn_ids` 必须是输入给模型的合法 ID 子集。
- `knowledge.statement` 必填；`knowledge.source_turn_ids` 不能为空且必须合法。
- 若 `knowledge` 含任何时间表达，`temporal_grounding` 必须非空且包含 reference_time + estimated + confidence。
- `evidence_status` 必填：
  - `mapped`：`source_turn_ids` 非空。
  - `weak`：`source_turn_ids` 非空，但对齐可信度不足。
  - `unmapped`：`source_turn_ids` 为空（或不合规）。
- `evidence_count` 必须等于 `len(source_turn_ids)`，若不一致由服务端覆盖。
- `event_confidence` 与 `evidence_confidence` 必须在 `[0,1]`。
- **禁止**输出“猜测性 turn_id”；无法对齐必须标记 `unmapped`。
- **不得**输出低价值寒暄事件（如“好的/收到/嗯”）。

**最小通过标准**
- `mapped` 或 `weak` 的事件才允许入图；`unmapped` 事件默认丢弃或短 TTL 冷存。
- 对于 `mapped` 事件，必须保证 `SUPPORTED_BY` 边可回链到 UtteranceEvidence。

#### 1.3.4 证据对齐修复伪代码（服务端强制执行）

```python
def repair_event_alignment(event, turns, vec_search):
    # 1) 基础校验
    if event.source_turn_ids and all(tid in turns.ids for tid in event.source_turn_ids):
        event.evidence_status = event.evidence_status or "mapped"
        event.evidence_count = len(event.source_turn_ids)
        return event

    # 2) 语义对齐（summary/desc -> turn）
    query = (event.summary or "") + " " + (event.desc or "")
    hits = vec_search(query, topk=5)  # 返回 [(turn_id, score), ...]
    hits = [h for h in hits if h.score >= 0.35]
    if not hits:
        event.source_turn_ids = []
        event.evidence_status = "unmapped"
        event.evidence_confidence = 0.0
        event.evidence_count = 0
        return event

    # 3) 取最小连续区间（减少噪声）
    top = select_min_span(hits, k=3)
    event.source_turn_ids = [h.turn_id for h in top]
    event.evidence_status = "weak"
    event.evidence_confidence = max(h.score for h in top)
    event.evidence_count = len(event.source_turn_ids)
    return event
```

**治理建议（与 TTL/裁剪挂钩）**
- `mapped`：正常 TTL；`SUPPORTED_BY` 取 top‑K 证据。
- `weak`：缩短 TTL 或降权；可限制 `SUPPORTED_BY` 数量。
- `unmapped`：默认丢弃；若保留，必须短 TTL 且不可进入 NEXT_EVENT 序列。

#### 1.3.5 统一抽取 Prompt 模板（强约束，必须使用）

**System Prompt（固定）**
```text
You are a specialized Temporal Knowledge Graph extraction system.
Task: extract BOTH semantic events and long-term knowledge from the dialogue segment.
Rules:
1) Event != turn. Do not create an event per turn.
2) Only output high-value events: commitments, decisions, plans, facts, state changes.
3) Each output item MUST be grounded by evidence using source_turn_ids from the allowed list.
4) If an event cannot be aligned, set evidence_status=unmapped and leave source_turn_ids empty.
5) Knowledge items MUST include non-empty source_turn_ids; otherwise omit them.
6) Output strict JSON. No extra text.
```

**User Prompt（动态）**
```text
Sample ID: {{session_id}}
Session Index: {{session_idx}}
Reference Time: {{reference_time}}
Allowed turn_ids (you must choose from this list only):
{{turn_id_list}}

Dialogue:
{{dialogue_with_turn_ids}}

Return JSON with schema:
{
  "events": [
    {
      "summary": "...",
      "desc": "...",
      "event_type": "Atomic|Process|Composite",
      "event_confidence": 0.0,
      "evidence_status": "mapped|weak|unmapped",
      "evidence_confidence": 0.0,
      "source_turn_ids": ["..."],
      "evidence_count": 0,
      "participants": ["..."],
      "time_hint": "...",
      "topic_id": "..."
    }
  ],
  "knowledge": [
    {
      "statement": "...",
      "fact_type": "fact|preference|task|rule",
      "speaker": "ActualName|Both|Unknown",
      "importance": "low|medium|high",
      "status": "open|done|cancelled|n/a",
      "scope": "permanent|until_changed|temporary",
      "source_turn_ids": ["..."],
      "mentions": ["..."],
      "temporal_grounding": [],
      "rationale": "..."
    }
  ]
}
```

#### 1.3.6 Few‑shot 示例（建议至少 2 条）

**示例 1：承诺/计划**
```text
Allowed turn_ids: [D1:1, D1:2, D1:3, D1:4]
Dialogue:
D1:1 Alice: We need to finalize the budget this week.
D1:2 Bob: I can draft the budget by Wednesday.
D1:3 Alice: Great, let's review it on Thursday.
D1:4 Bob: OK.
```
期望输出：
```json
{
  "events": [
    {
      "summary": "Bob commits to draft the budget by Wednesday",
      "desc": "Bob will prepare the budget draft; review planned on Thursday",
      "event_type": "Process",
      "event_confidence": 0.86,
      "evidence_status": "mapped",
      "evidence_confidence": 0.82,
      "source_turn_ids": ["D1:2", "D1:3"],
      "evidence_count": 2,
      "participants": ["Bob", "Alice"],
      "time_hint": "by Wednesday; review on Thursday",
      "topic_id": "budget"
    }
  ]
}
```

**示例 2：事实/状态变更**
```text
Allowed turn_ids: [D2:1, D2:2, D2:3]
Dialogue:
D2:1 User: I moved to Shanghai last month.
D2:2 Assistant: Noted.
D2:3 User: My new address is near Jing'an Temple.
```
期望输出：
```json
{
  "events": [
    {
      "summary": "User relocated to Shanghai last month",
      "desc": "User states a recent move; new address near Jing'an Temple",
      "event_type": "Atomic",
      "event_confidence": 0.83,
      "evidence_status": "mapped",
      "evidence_confidence": 0.80,
      "source_turn_ids": ["D2:1", "D2:3"],
      "evidence_count": 2,
      "participants": ["User"],
      "time_hint": "last month",
      "topic_id": "relocation"
    }
  ]
}
```

#### 1.3.7 长 Session 分段（max_turns）
当 session 过长（建议 > 120 turns 或 > 12k tokens），必须先做分段，再对每段做统一抽取：

**分段输出 Schema（内部结构，非对外接口）**
```json
{
  "segments": [
    {
      "session_idx": 1,
      "turn_id_range": ["D1:3", "D1:12"]
    }
  ]
}
```

**强约束**
- `turn_id_range` 必须来自输入 turn_id 列表，且为连续区间。
- 不做显式话题切分；仅按 session 边界 + max_turns 切块。

**执行顺序**
1) 分段切分 → 2) 每段统一抽取 → 3) 证据对齐修复 → 4) 写图。

补充执行细则：
- **分段必须保持 session 边界**：先按 `session_idx` 分组，再在每个 session 内按 `max_turns` 切块。
- **并行抽取**：每个 session/分段可并发调用（受并发上限控制），但结果需按 segment_index 稳定排序合并。
- **对齐 embedding 批量化**：证据对齐阶段按 segment 聚合 turns / event queries，使用批量 embedding 降低请求次数。
- **对齐 embedding 并发上限**：通过配置限制同时进行的 embedding 批量调用，避免供应商限流。

### 1.4 知识层：统一抽取 Facts/Knowledge

统一抽取器在同一次调用中输出 `knowledge` 列表，写入 **Knowledge/Fact 层**：

- 抽取过程：
  - 使用 `dialog_tkg_unified_extractor_v1` 对分段会话进行处理；
  - 为每条抽取出的事实创建 `Knowledge/Fact{schema_version, buckets_meta, data}` 节点。

- 与事件/证据的关系（遵循终极图谱 Schema）：
  - `Knowledge -[:DESCRIBES]-> Event/Entity`：表示该事实描述了哪些事件或实体；
  - `Knowledge -[:SUPPORTED_BY]-> UtteranceEvidence/MediaSegment/TextEvidence`（可选）：
    - 通过证据层节点建立事实的证据链；
  - 保留 `source_turn_ids`：
    - 作为辅助审计字段，指向参与该事实形成的 turn 序列；
    - 与图上的 SUPPORTED_BY / DESCRIBES 边形成闭环，保证**可回放的 provenance**。

---

## 2. 向量与检索（与 Schema 对齐的双层入口）

### 2.1 向量源

- `locomo_text_pipeline`
  - 作用对象：`Knowledge/Fact` 文本表示；
  - 设计目标：保持与 LoCoMo benchmark 一致的 embedding / payload 语义；
  - 用途：为事实层提供唯一文本向量源，支撑 `fact_search`。

- `tkg_dialog_utterance_index_v1`
  - 作用对象：`UtteranceEvidence`（证据层原话）；
  - 设计目标：为对话中“谁在什么上下文说过什么”提供直接向量召回；
  - 用途：
    - 作为事件级候选召回入口：先召回相关 UtteranceEvidence，再通过 `SUPPORTED_BY` 找到相关 Event；
    - 作为图扩展入口：基于原话相似度扩展邻近证据/事件子图。

> 说明：按照终极图谱的分层设计，**Fact 与 UtteranceEvidence 的向量源严格分离**，避免混用导致语义歧义。

### 2.2 检索入口与路径

统一的检索入口可以抽象为两类：

1. **事实向量检索（Fact-centric）**
   - 入口：`fact_search`，仅在 `locomo_text_pipeline` 中检索；
   - 路径：
     - Query → 相似 `Knowledge/Fact` → `DESCRIBES` → 相关 `Event/Entity` → `SUPPORTED_BY` → 证据层节点；
   - 适用场景：问“发生过什么事实”、“长期记忆中有哪些结论/承诺”。

2. **证据/事件召回（Evidence/Event-centric）**
   - 入口：
     - 图关系：`NEXT_EVENT` / `OCCURS_AT` / `INVOLVES` / `SUPPORTED_BY` 等；
     - Utterance 向量：`tkg_dialog_utterance_index_v1`；
   - 路径示例：
     - Query → UtteranceEvidence 向量召回 → `SUPPORTED_BY` → Event → 相关 Facts；
     - Query → 已知 Event/Entity → 沿图关系扩展（NEXT_EVENT / TEMPORALLY_CONTAINS / INVOLVES）。

> 对齐点：
> - 事实层只用 `locomo_text_pipeline`；
> - 证据层（UtteranceEvidence）只用 `tkg_dialog_utterance_index_v1`；
> - Event 本身是否向量化可以按需要扩展，但**不在本文件中强制约束**。

---

## 3. 与终极图谱 Schema 的映射关系

为避免歧义，下面显式给出本管线与 `TKG-Graph-v1.0-Ultimate.md` 的对应关系：

- **节点层级对齐**：
  - Perception / 证据层：
    - `UtteranceEvidence`（本文件的 turn 级原话节点）
    - `MediaSegment`、`TimeSlice` 等
  - Cognition / 实体事件层：
    - `Event{Atomic/Process/Composite}`（从会话/话题段抽取的抽象语义事件）
    - `Entity{Person/Object/Agent...}`
  - Knowledge / 事实层：
    - `Knowledge/Fact{schema_version, buckets_meta, data}`

- **关键边对齐**：
  - `Event -[:SUPPORTED_BY]-> UtteranceEvidence/MediaSegment/TextEvidence`
  - `UtteranceEvidence -[:SPOKEN_BY]-> Entity(Person)`
  - `TimeSlice -[:TEMPORALLY_CONTAINS]-> UtteranceEvidence`
  - `Event -[:OCCURS_AT]-> TimeSlice/SpatioTemporalRegion`
  - `Event -[:INVOLVES]-> Entity`
  - `Knowledge -[:DESCRIBES]-> Event/Entity`

> 重要澄清：
> - 术语“turn”在本文件中**仅指对话轮次**，在图中体现在 UtteranceEvidence 等证据节点上；
> - 术语“Event”严格对应终极图谱中的 Event 节点，是从整段会话/话题段抽取的高阶语义单元，
>   **不再与 turn 做 1:1 绑定**。

---

## 4. 设计意图小结

1. **证据先行**：所有 turn 级信息都在 UtteranceEvidence / MediaSegment / TimeSlice 等证据层完整记录，保证可回放的 provenance；
2. **事件抽象**：Event 只承载“值得记忆和推理的语义事件”，数量远少于 turn，便于查询与推理；
3. **事实归档**：Knowledge/Fact 进一步在事件之上做聚合，服务长期检索和统计分析；
4. **双层向量检索**：事实向量与证据向量分离，既能做高层语义检索，又能精确回落到原话证据；
5. **与终极图谱完全对齐**：节点/边命名和职责与 `TKG-Graph-v1.0-Ultimate.md` 一致，避免不同实现/文档之间的歧义。

### 4.1 事件抽象原则（防止“turn=event”混淆）
- 创建 Event 的触发条件：出现承诺/决策/计划/事实陈述/状态变更等**高阶语义单元**；普通“收到/好的”等冗余turn不物化为 Event，仅保留在证据层。
- 一个 Event 可覆盖多个 turn；一个 turn 可支撑多个 Event（多义话语）。
- NEXT_EVENT 用于事件级序列（语义或时间），**不得再用“turn顺序”作为事件顺序**。

### 4.2 物化与治理（去噪与裁剪）
- **必建 Event**：高价值语义（承诺/结论/关键事实）；
- **可选 Event**：若事件价值低，则仅保留 UtteranceEvidence + 向量召回，不物化 Event；
- **TTL / importance**：
  - 证据层：低 TTL / 可冷存；
  - 事件层：较长 TTL；仅保留 top-K SUPPORTED_BY 证据引用，超限裁剪；
- **去重**：跨 turn 重复表达的同一事件合并为单 Event，保留多条 SUPPORTED_BY 证据以提高置信度。

### 4.3 五路并行检索（证据层命中 → 事件层回链）
1) Fact 向量检索（locomo_text_pipeline）  
   - 命中：Knowledge/Fact。  
   - 回链：DESCRIBES/DERIVED_FROM -> Event（语义层）-> SUPPORTED_BY -> Evidence（Utterance/Segment）。
2) Utterance 向量检索（tkg_dialog_utterance_index_v1）  
   - 命中：UtteranceEvidence（证据层）。  
   - 回链：SUPPORTED_BY^-1 -> Event（语义层）；可再 INVOLVES/NEXT_EVENT 展开相关事件；若无法回链，仍返回该 Utterance 作为精确证据并标注“未映射事件”。
3) 图关系检索（NEXT_EVENT / INVOLVES / Speaker / TimeSlice）  
   - 命中：Event 或邻接实体/时间片。  
   - 回链：SUPPORTED_BY -> Evidence 获取原话/片段；必要时沿 NEXT_EVENT 取邻近事件。
4) 时间/媒资切片检索（TimeSlice/MediaSegment）  
   - 命中：TimeSlice 或 Segment。  
   - 回链：TEMPORALLY_CONTAINS/CONTAINS -> UtteranceEvidence -> SUPPORTED_BY^-1 -> Event，或 Segment -> Event 直接挂接。
5) 说话人/实体检索（Speaker/Entity 画像）  
   - 命中：Entity(Person/Agent)。  
   - 回链：SPOKEN_BY^-1 -> UtteranceEvidence -> SUPPORTED_BY^-1 -> Event；或 INVOLVES^-1 -> Event 直接触达语义事件。

#### 4.3.1 dialog_v2 五路实现对齐（当前API行为，便于工程落地）
- **并行路线**：fact（locomo）、utterance（tkg_dialog_utterance_index_v1）、graph（NEXT_EVENT 等）、entity、time 共五路同时执行，最后做去重与融合。
- **命中与回链**：
  - fact 命中 Knowledge/Fact：取 DESCRIBES→Event，再 SUPPORTED_BY→Evidence。
  - utterance 命中 UtteranceEvidence：取 SUPPORTED_BY^-1→Event；若未映射事件，直接返回该 Utterance 但标注“未回链到事件”。
  - graph 命中 Event：直接返回 Event，并补齐其证据（graph_explain_event_evidence）。
  - entity/time 路线：解析 Entity/TimeSlice 后列出关联 Event，再回链证据。
- **ID 规范化**：
  - 返回优先使用“逻辑/benchmark友好”的 event_id（如 conv-26_D1_3），解释/回溯可使用底层 TKG event id；需显式存储两者映射，防止混淆。
- **返回去重**：同一路或跨路线命中同一事件，需按事件粒度去重；证据按置信度/时间排序。

### 4.4 返回结构（避免歧义）
- 主体：Event（id, summary, type, time_range, participants...）。
- 附带：Evidence[]（每条含 type/raw_text或uri/turn_id/time_range/speaker/confidence/source_turn_id/time_origin/provenance.model_version）。
- 回退：当只命中证据且暂未映射 Event，返回证据并显式标注“未回链到事件”。

### 4.5 风险/检查点
- 回链完整性：五路命中后都能落到 Event，再回证据；防止断链返回纯文本片段。
- 去重与融合：多路命中同一事件时去重；评分融合、证据按置信度/时间排序。
- 物化门控：避免“每turn=Event”导致爆炸；仅在高价值语义时物化事件。
- 审计一致性：Evidence 必带 source_turn_id、time_origin、provenance.model_version，确保可追溯。
- 证据对齐质量：`evidence_status` 为 weak/unmapped 的事件必须被降权或短 TTL；避免污染事件层。

---

## 5. 施工对齐指南（与现有代码适配）

以下检查项用于将“turn=证据、session/话题段=语义事件”的方案平滑落地到现有代码（modules/memory/*）：

### 5.1 写入链路改造点
- **session_write.py / dialog_tkg_graph_v1.py**：
  - 仅为高价值语义生成 Event，普通 turn 只写 UtteranceEvidence。
  - SUPPORTED_BY 必填，保证 UtteranceEvidence → Event 回链可行；无对应 Event 时保留 Evidence，Event 可缺省。
  - OCCURS_AT 使用参与证据的时间范围推导；INVOLVES 依据抽取到的实体填充。
  - Session 不入图作为节点；仅保留 `TimeSlice(kind=dialog_session)` 与 `MediaSegment(modality=text)` 作为锚点。
  - 事件必须输出 `source_turn_ids/evidence_status/evidence_confidence/event_confidence`；缺失则触发对齐修复或丢弃。
- **知识抽取（dialog_tkg_unified_extractor_v1 的 knowledge 输出）**：
  - DESCRIBES 指向 Event/Entity；SUPPORTED_BY 指向 UtteranceEvidence/Segment；source_turn_ids 保留审计。

### 5.2 检索链路改造点（retrieval dialog v2 五路）
- fact 路径：locomo_text_pipeline 命中 Fact → DESCRIBES → Event → SUPPORTED_BY → Evidence。
- utterance 路径：tkg_dialog_utterance_index_v1 命中 UtteranceEvidence → SUPPORTED_BY^-1 → Event；若缺少 Event，返回证据并标注“未映射事件”。
- 图关系路径：NEXT_EVENT / INVOLVES / Speaker / TimeSlice 命中 Event/邻居；再 SUPPORTED_BY 取证据。
- 时间/媒资路径：TimeSlice/Segment 命中 → CONTAINS/TEMPORALLY_CONTAINS → UtteranceEvidence → SUPPORTED_BY^-1 → Event。
- 说话人/实体路径：Entity 命中 → SPOKEN_BY^-1/INVOLVES^-1 → Event → SUPPORTED_BY → Evidence。

### 5.3 proto/接口兼容性要求
- Event id：对外返回使用逻辑事件 id（兼容 benchmark），解释/溯源使用图内 event_id（TKG id）。
- Evidence 结构：需包含 type/raw_text或uri/turn_id/time_range/speaker/confidence/source_turn_id/time_origin/provenance.model_version。
- 当仅命中 Evidence 且无法映射 Event：允许返回证据，显式标注“unmapped_to_event=true”。
- NEXT_EVENT 语义：事件级顺序（语义/时间），不得再用“turn顺序=事件顺序”。

### 5.4 数据治理与裁剪
- Event 物化门槛：承诺/决策/计划/事实陈述/状态变更为必建；闲聊/确认类默认不物化 Event。
- SUPPORTED_BY 证据上限：按置信度/时间取 top-K，超限裁剪；保留 source_turn_ids 全量以便审计。
- TTL 分层：Evidence 低 TTL 可冷存；Event 较长 TTL；Fact 依据价值策略设置 TTL/importance。

### 5.5 回归验证建议
- 单测：基于 test_retrieval_dialog_v2 覆盖五路命中与去重、回链到 Event + Evidence 的断言。
- 集成：检查 “命中 Utterance 无事件” 场景是否仍然返回证据且带 unmapped 标记。
- 性能：验证大度数节点（单 Session 多 Utterance）下查询延迟是否可接受；必要时对 SUPPORTED_BY 做 top-K。

### 5.6 风险清单
- 抽取器未产出 Event 时的回链断裂：需保证 Evidence 可直接返回并显式标注未映射。
- 旧数据兼容：历史“turn=Event”数据需要迁移/降级策略，否则检索结果混杂。
- 标识混用：逻辑事件 id 与 TKG event id 混淆会影响 explain/溯源，接口需显式区分。
- 关系过饱和：缺少 top-K/TTL 时 SUPPORTED_BY 可能爆炸，需按置信度/时间裁剪。

---

## 6. 迁移与落地步骤（建议顺序）
1) Schema 对齐：确认 Event/UtteranceEvidence/Knowledge 节点与 SUPPORTED_BY/OCCURS_AT/INVOLVES/NEXT_EVENT 映射无误。
2) 抽取策略调整：将“每 turn=Event”切换为“高阶语义事件抽取”；补充抽取器输出 SUPPORTED_BY 证据集合。
3) 写入链路修改：session_write/dialog_tkg_graph_v1 仅物化高价值事件；UtteranceEvidence 全量写入。
4) 检索回链完善：retrieval dialog v2 的五路路径按本文件描述落地，支持 unmapped 证据回退。
5) 去重与融合：多路命中同一 Event 的合并策略、证据排序策略落地。
6) 监控与回归：补充单测/集成测试；监控查询延迟与证据链完整率；设定裁剪/TTL 参数默认值。

- 兼容性：已有 dialog_v2 API 返回体以 Event+Evidence 为主，若仅命中证据需明确标注未映射事件，避免前端/评测将其误解为“事件级命中”。

---

## 7. 实施清单（文件级，唯一施工参考）

### 7.1 新增/修改文件与功能点
- `modules/memory/contracts/graph_models.py`  
  - 扩展 Event 模型：新增 `evidence_status/evidence_confidence/event_confidence/evidence_count/topic_id`（全部可选字段）。
  - 目的：事件治理与 TTL 策略有结构化落点。

- `modules/memory/application/prompts/dialog_tkg_unified_extractor_system_prompt_v1.txt`  
  - 统一抽取 System Prompt（事件 + 知识 + 严格 JSON 输出）。

- `modules/memory/application/dialog_tkg_unified_extractor_v1.py`（新增）  
  - 统一抽取入口：按本文件 1.3.3/1.3.5/1.3.7 规范产出 events + knowledge。
  - 包含：session 边界分段（max_turns）、并发抽取、合法 turn_id 校验、事件证据对齐修复（批量 embedding + 并发限流）。

- `modules/memory/application/knowledge_extractor_dialog_tkg_v1.py`  
  - 保留为 benchmark 对齐/对照参考，不再作为主流程入口。

- `modules/memory/session_write.py`  
  - 改为统一抽取入口：单次调用产出 events + knowledge，再写图/向量。
  - 对 `unmapped` 事件按策略丢弃或短 TTL 冷存；trace 中记录 mapped/weak/unmapped 计数。

- `modules/memory/domain/dialog_tkg_graph_v1.py`  
  - 重构：不再“每 turn 一个 Event”。  
  - 输入：turn 证据 + 事件列表。  
  - 输出：Event 节点 + Event->UtteranceEvidence 的 SUPPORTED_BY 边；NEXT_EVENT 按事件顺序。
  - 事件缺失时保留 UtteranceEvidence + TimeSlice/Segment 锚点。

- `modules/memory/domain/dialog_tkg_vector_index_v1.py`  
  - 放宽约束：utterance index 不要求与 event 一一对应。  
  - metadata 中 `tkg_event_id` 可为空；必须保留 `tkg_utterance_id` 与 turn_index。

- `modules/memory/retrieval.py`  
  - dialog_v2：utterance 向量命中时，若 `tkg_event_id` 缺失，直接返回 Evidence 并标记 `unmapped_to_event=true`。  
  - 事件对齐评分时纳入 `evidence_status`（mapped > weak > unmapped）。

- `modules/memory/application/config.py` + `modules/memory/config/memory.config.yaml`  
  - 增加事件抽取与治理配置项（阈值/TTL/对齐策略）。  
- 示例：`memory.dialog.event_alignment.top_k`, `memory.dialog.event_alignment.min_score`, `memory.dialog.event_alignment.embed_batch_size`, `memory.dialog.event_ttl.{mapped,weak,unmapped}`。

### 7.2 图谱关系与字段映射
- `Event.evidence_status` 决定 TTL 与是否进入 NEXT_EVENT。  
- `Event.source_turn_ids` 必须能回链到 `UtteranceEvidence`（否则事件无效）。  
- `SUPPORTED_BY` 是事件级硬约束边，不允许缺失（除非事件被丢弃）。

### 7.3 参数基线（最终建议值，作为默认口径）
以下参数建议落入配置文件（如 `modules/memory/config/memory.config.yaml`），并在实现中读取：

- `memory.dialog.event_alignment.top_k = 3`  
  理由：保守起步，优先减少噪声。
- `memory.dialog.event_alignment.min_score = 0.35`  
  理由：对齐阈值下限，低于此值易误绑。
- `memory.dialog.event_alignment.embed_batch_size = 128`  
  理由：对齐阶段 turn/query embedding 批量化，减少网络请求次数。
- `memory.dialog.event_alignment.embed_concurrency = 8`  
  理由：embedding 并发上限，与抽取并发保持一致，减少排队等待。
- `memory.dialog.event_gate.min_event_confidence = 0.4`  
  理由：初期放宽准入，后续可逐步收紧。
- `memory.dialog.event_gate.max_events_per_session = 0`  
  理由：不设上限，避免截断真实事件（0 表示不限制）。
- `memory.dialog.event_supported_by_topk = 5`  
  理由：SUPPORTED_BY 证据上限，避免关系过饱和。
- `memory.dialog.event_ttl.mapped = 0`  
  理由：核心资产，不设 TTL。
- `memory.dialog.event_ttl.weak = "7d"`  
  理由：弱对齐事件短期保留，便于回放与评估。
- `memory.dialog.event_ttl.unmapped = "discard"`  
  理由：无证据锚点，直接丢弃。
- `memory.search.graph.rel_whitelist += [SUPPORTED_BY, TEMPORALLY_CONTAINS, INVOLVES]`  
  理由：保证证据回链与实体/时间路径可用。
  - `CONTAINS_EVIDENCE` 视需要可选加入（非强制）。

---

## 8. 验收测试清单（能让结果一目了然）

### 8.1 单元测试（必须）
- `modules/memory/tests/unit/test_dialog_tkg_unified_extractor_basics.py`  
  - 断言统一抽取 prompt 加载、解析与分段逻辑正确。

- `modules/memory/tests/unit/test_dialog_tkg_graph_v1_event_mapping.py`  
  - 断言：Event 数量来自 extractor，不随 turn 数变化。  
  - 断言：Event->UtteranceEvidence 的 SUPPORTED_BY 正确。

- `modules/memory/tests/unit/test_dialog_tkg_vector_index_unmapped.py`  
  - 断言：utterance entry 允许 `tkg_event_id=None`，并保留 `tkg_utterance_id`。

- `modules/memory/tests/unit/test_retrieval_dialog_v2_unmapped_evidence.py`  
  - 断言：utterance 命中无事件时返回 evidence，且带 `unmapped_to_event=true`。

### 8.2 集成测试（必须）
- `modules/memory/tests/integration/test_session_write_event_pipeline.py`  
  - 全链路：turn 写入 → event 抽取 → graph upsert → retrieval 回链。
  - 断言：mapped 事件能回链证据；unmapped 事件不进入 NEXT_EVENT。

### 8.3 指标/监控验收（建议）
- `mapped/weak/unmapped` 比例的统计与阈值报警。  
- `Event -> Evidence` 回链完整率 >= 95%。  
- 长 session（> 80 turns）抽取延迟不超过既定 SLA。
