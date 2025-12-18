# 反事实查询 (Counterfactual Query) 测试报告

**日期**: 2025-12-18  
**数据集**: LoCoMo conv-26, conv-30  
**图谱**: MOYAN V2 TKG (108 nodes, 354 edges)

---

## 📋 什么是反事实查询？

反事实查询是指询问**某人在某天没有去某地**或**某事件没有发生**的查询类型。这需要系统能够：
1. 理解"缺失"的语义
2. 从"没有记录"推断"未发生"
3. 进行时间对比和逻辑推理

---

## 🎯 测试查询

### 查询问题
**"Caroline 在 May 8, 2023 (对话当天) 有去 LGBTQ support group 吗？"**

### 正确答案
**没有。**

Caroline 在 May 8, 2023 **没有**去 LGBTQ support group。

### 理由
1. 她在 **May 7, 2023** 去了 support group
2. May 8 当天她在和 Melanie 对话，谈论 May 7 的经历
3. 对话中她使用"yesterday"（过去时），说明不是当天去的
4. 图谱中没有任何 May 8 去 support group 的记录

---

## 🔍 TKG 系统的反事实推理能力测试

### ✅ 系统能做到的

1. **存储时间信息**
   - Knowledge 节点包含 `temporal_grounding`
   - 记录了 "yesterday" → "2023-05-07" 的时间推断

2. **查询特定事件**
   ```cypher
   MATCH (k:Knowledge)
   WHERE k.summary CONTAINS 'support group'
   RETURN k.summary, k.data
   ```
   成功找到 May 7 的记录

3. **检测记录缺失**
   ```cypher
   MATCH (k:Knowledge)
   WHERE k.data CONTAINS '2023-05-08'
   RETURN count(k)
   ```
   确认 May 8 无记录

### 🤔 部分支持的

1. **时间信息的可访问性**
   - 时间在 `Knowledge.data` (JSON string) 中
   - 需要解析 JSON 才能查询
   - 没有直接的时间属性索引

2. **时间对比能力**
   - 可以通过 JSON 解析做时间过滤
   - 但效率较低，不支持范围查询

### ❌ 需要 LLM 层推理的

1. **理解"缺失 = 未发生"**
   - 图谱只能告诉你"没有记录"
   - 不能自动推断"因此未发生"
   - 需要 LLM 解释这个逻辑跳跃

2. **时间语义理解**
   - "yesterday" vs "today" vs "tomorrow"
   - May 7 vs May 8 的时间关系
   - 需要 LLM 理解日期差异

3. **语境推理**
   - Caroline 说"yesterday 去了"
   - 意味着今天（May 8）没去
   - 这种推理需要常识和语境理解

---

## 📊 测试结果

| 能力维度 | 支持程度 | 说明 |
|---------|---------|------|
| 时间信息存储 | ✅ 完全支持 | temporal_grounding 记录完整 |
| 正面证据检索 | ✅ 完全支持 | 可找到 May 7 的记录 |
| 缺失检测 | ✅ 完全支持 | 可确认 May 8 无记录 |
| 时间索引查询 | 🤔 部分支持 | 需要解析 JSON |
| 时间范围过滤 | ❌ 不支持 | 无时间属性索引 |
| 反事实推理 | ❌ 需 LLM | 从缺失推断未发生 |

---

## 🔧 优化建议

### 1. Schema 层优化：时间属性提取

**当前结构**:
```json
{
  "summary": "Caroline attended LGBTQ support group on May 7, 2023",
  "data": "{\"temporal_grounding\": [{\"estimated\": \"2023-05-07\"}]}"
}
```

**优化后**:
```cypher
CREATE (k:Knowledge {
  summary: "...",
  event_date: date("2023-05-07"),  // 提取为独立属性
  event_time_start: datetime("2023-05-07T00:00:00"),
  event_time_end: datetime("2023-05-07T23:59:59")
})
CREATE INDEX ON :Knowledge(event_date)
```

**好处**:
- 支持直接的时间查询
- 支持时间范围过滤
- 提升查询效率

### 2. 图谱层优化：时间覆盖完整性

**方案**: 创建连续的 TimeSlice 覆盖整个时间轴

```cypher
// 为每天创建 TimeSlice
CREATE (t1:TimeSlice {date: "2023-05-06", has_events: false})
CREATE (t27:TimeSlice {date: "2023-05-07", has_events: true})
CREATE (t3:TimeSlice {date: "2023-05-08", has_events: true})  // 对话本身

// 事件与 TimeSlice 关联
MATCH (e:Event), (t:TimeSlice {date: "2023-05-07"})
WHERE e.event_date = "2023-05-07"
CREATE (e)-[:OCCURRED_IN]->(t)
```

**好处**:
- 显式标记"空白"时间段
- 可以查询"哪些天没有事件"
- 支持时间连续性验证

### 3. LLM 层优化：反事实推理 Prompt

**在 QA Prompt 中加入专门的指令**:

```
系统指令：反事实查询处理规则

当用户询问"某人在某天是否去了某地"时，请遵循以下步骤：

1. 检索该人去该地的所有记录
2. 检查每条记录的日期
3. 如果找到的记录日期与询问日期不符：
   - 明确回答"没有"或"没有证据表明"
   - 列出实际发生的日期作为对比
   - 解释为什么可以推断"未发生"

示例回答模板：
"没有。根据记录，Caroline 在 **May 7, 2023** 参加了 LGBTQ support group，
 但没有证据表明她在 **May 8, 2023** 参加过。对话中她使用'yesterday'
 描述这次经历，说明她在对话当天（May 8）并未去。"
```

---

## 💡 其他可测试的反事实查询

基于 conv-26 和 conv-30 的对话内容：

1. **"Caroline 在 May 6, 2023 有去 support group 吗？"**
   - 答案：没有（May 7 才去）

2. **"Caroline 在 May 9, 2023 有去 support group 吗？"**
   - 答案：没有记录（只有 May 7 的记录）

3. **"Melanie 在 May 7, 2023 有去游泳吗？"**
   - 答案：没有（她只是**计划**去，在对话结束后）

4. **"Jon 在 January 20, 2023 有去银行上班吗？"** (conv-30)
   - 答案：没有（他 Jan 19 失业了）

---

## 🎯 结论

### 当前能力

MOYAN V2 TKG 系统**可以支持反事实查询**，但需要三层协同：

1. **图谱层 (✅)**: 存储了必要的时间信息和事件记录
2. **检索层 (🤔)**: 能找到相关证据，但时间过滤能力有限
3. **LLM 层 (必需)**: 负责从"缺失"推理"未发生"

### 核心挑战

反事实推理的核心挑战在于**否定证据的推理**：
- 图谱擅长回答"发生了什么"
- 但不直接回答"没发生什么"
- 需要通过"缺失"来间接推断"未发生"

### 最佳实践

完整的反事实查询流程应该是：
1. **图谱查询**: 找出所有相关的正面记录
2. **时间过滤**: 筛选出符合时间条件的记录
3. **LLM 推理**: 如果无匹配记录，推断为"未发生"
4. **证据支持**: 提供实际发生的时间作为对比

---

*报告生成时间: 2025-12-18*  
*测试数据: conv-26 (Caroline & Melanie), conv-30 (Jon & Gina)*  
*图谱规模: 108 nodes, 354 edges*
