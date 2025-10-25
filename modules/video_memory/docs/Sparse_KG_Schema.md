# 稀疏事件图（Sparse‑KG）最小可用Schema

目标：以最小集合的节点/边/属性定义，支持“时序锚定 + 语义检索 + 跨模态引用”，并提供版本与兼容策略。

## 1. 设计原则
- 事件为一等公民：所有语义均以 `Event` 为时间锚点；
- 物理切分与语义解耦：事件可跨越一个或多个Segment，但必须能追溯到产生时的 `segment_id` 列表；
- 版本化：所有实体含 `schema_version` 与 `source_model`。

## 2. 节点定义
- Event
  - id: string
  - type: enum（如 `scene_cut`/`action`/`speech`/`object_enter`）
  - t: number（秒，观测时间轴）
  - t_end: number|null（可选区间）
  - segment_ids: string[]（发生时覆盖到的段ID集合）
  - attrs: object（置信度、强度、模型特征摘要等）
  - schema_version: string（如 `kg.v1`）
  - source_model: string（如 `detect.histogram@1.2.0`）

- Entity
  - id: string
  - type: enum（`person`/`vehicle`/`object`/`place`/`speech_speaker`）
  - attrs: object（颜色、衣着、OCR文本等）
  - schema_version, source_model

## 3. 边定义
- occurs_in: Event -> Segment（`segment_id`作为外键引用，便于分片存储）
- refers_to: Event -> Entity（事件涉及的实体）
- next_of_type: Event -> Event（同类型事件的时序链）
- co_occurs: Event -> Event（时间重叠或接近阈值内的相关事件）

## 4. JSON Schema（片段）
```json
{
  "$id": "https://example.com/sparse-kg.schema.json",
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "title": "SparseKG.v1",
  "type": "object",
  "required": ["nodes", "edges", "schema_version"],
  "properties": {
    "schema_version": {"type": "string", "const": "kg.v1"},
    "nodes": {
      "type": "array",
      "items": {
        "oneOf": [
          {
            "type": "object",
            "required": ["kind", "id", "type", "t", "segment_ids"],
            "properties": {
              "kind": {"const": "event"},
              "id": {"type": "string"},
              "type": {"type": "string"},
              "t": {"type": "number"},
              "t_end": {"type": ["number", "null"]},
              "segment_ids": {"type": "array", "items": {"type": "string"}},
              "attrs": {"type": "object"},
              "source_model": {"type": "string"}
            }
          },
          {
            "type": "object",
            "required": ["kind", "id", "type"],
            "properties": {
              "kind": {"const": "entity"},
              "id": {"type": "string"},
              "type": {"type": "string"},
              "attrs": {"type": "object"},
              "source_model": {"type": "string"}
            }
          }
        ]
      }
    },
    "edges": {
      "type": "array",
      "items": {
        "type": "object",
        "required": ["rel", "from", "to"],
        "properties": {
          "rel": {"type": "string"},
          "from": {"type": "string"},
          "to": {"type": "string"},
          "attrs": {"type": "object"}
        }
      }
    }
  }
}
```

## 5. 版本与兼容
- 仅新增字段：小版本递增，向后兼容；
- 变更字段/含义：主版本递增，并保留兼容解析层；
- 事件类型枚举扩展：通过 `registry` 配置对齐检索端与分析端。

