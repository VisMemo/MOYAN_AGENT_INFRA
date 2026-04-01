# Schema 与 Prompt 改进报告：提升时空锚定精度

## 1. 改进背景
根据深度审计，当前系统在 **Temporal Grounding（时空锚定）** 和 **细节保留** 方面存在显著缺陷：
1. **相对时间丢失**：LLM 忽略了 "last Friday" 等相对时间，导致 Fact 变成了无时间属性的陈述。
2. **实体细节丢失**：特定书名、地点等被过度概括。
3. **TimeSlice 关联弱**：仅依赖 Session 级别的粗粒度关联，缺乏 Fact 内部的时间精度。

## 2. 改进方案

### 2.1 Schema 升级 (FactItem v3)
在 `benchmark/text_pipeline_locomo/schema.py` 中新增 `temporal_grounding` 字段，结构如下：

```python
temporal_grounding: List[Dict[str, str]]
# 示例结构
[
  {
    "text": "last Friday",          # 原文提及
    "reference_time": "2023-07-15", # 上下文 Session 时间
    "estimated": "2023-07-07",      # LLM 推算的绝对时间 (ISO 8601)
    "confidence": "high"
  }
]
```

**价值**：
- 允许系统在入库时不仅根据 Session 关联 TimeSlice，还可以根据 `estimated` 时间创建更细粒度的 **Micro-TimeSlice** 或直接索引 Fact 的有效时间。
- 保留了 `text` (原文)，便于后续溯源和验证。

### 2.2 Prompt 重写 (Temporal-Aware)
完全重写了 `locomo_fact_extractor.py` 的 System Prompt，引入以下核心指令：

1. **强制时间解析 (Time Resolution)**：
   > "Crucially, you must RESOLVE relative time expressions (e.g., 'last Friday') into ABSOLUTE dates based on the session timestamp provided in the context."

2. **细节保留 (Detail Preservation)**：
   > "Do NOT generalize specific entities. BAD: 'She read a book.' GOOD: 'She read the book \"Charlotte's Web\".'"

3. **上下文感知**：
   明确告知 LLM 使用 header 中的 `[Session X] (YYYY-MM-DD)` 作为 Reference Time。

## 3. 预期效果对比

### 场景 A：Caroline 的会议
*   **Before**: "Caroline went to a council meeting for adoption." (无时间)
*   **After**: 
    *   **Statement**: "Caroline went to an adoption council meeting on **Friday, July 7th, 2023**."
    *   **Temporal Grounding**: `{"text": "Last Friday", "estimated": "2023-07-07"}`

### 场景 B：Melanie 的书
*   **Before**: (被忽略或概括为 "She reads books")
*   **After**: 
    *   **Statement**: "Melanie read the book '**Nothing is Impossible**'."
    *   **Mentions**: `["Nothing is Impossible"]`

## 4. 后续建议
1.  **执行重新抽取**：使用新脚本对 `conv-26` 进行重新抽取，验证 `temporal_grounding` 的填充率。
2.  **入库逻辑升级**：修改 `locomo_fact_to_graph.py`，利用 `estimated` 时间：
    *   如果 `confidence` 为 high，可以将 Fact 的 `valid_from` / `valid_to` 设置为该日期。
    *   可以创建指向具体日期的 `HAPPENED_AT` 边，而不仅仅是 `CONTAINS` (Session)。
