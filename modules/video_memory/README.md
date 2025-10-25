# Video Memory 模块（设计阶段补充）

## 职责

Video Memory 模块包含两条互补链路：
- 输入规范化链路：将 RTSP/HLS/MP4 转换为固定窗口时间链表（W=4s, S=2s），产出 Segment Manifest 与 `segments.created` 事件，并作为稀疏事件图（Sparse‑KG）的时间锚。
- 检索理解链路：基于“方案②优先、方案①兜底”的检索与语义理解策略，为上层任务提供可解释结果与证据回显。

注：当前阶段聚焦“输入规范化链路”的契约设计与文档完善，检索理解链路维持既有设计。

## 文档导航
- 主文档（输入→时间链表+稀疏事件图）：`modules/video_memory/docs/视频输入 → 时间链表 + 稀疏事件图（Timeline + Sparse‑KG）.md`
- 时间链表不变量：`modules/video_memory/docs/Timeline_Invariants.md`
- 稀疏事件图Schema：`modules/video_memory/docs/Sparse_KG_Schema.md`
- 可观测性规范：`modules/video_memory/docs/Observability.md`
- 安全与治理：`modules/video_memory/docs/Security_and_Governance.md`
- GOP与切分策略：`modules/video_memory/docs/GOP_and_Cutting_Strategy.md`
- API契约（v1）：`modules/video_memory/docs/API_Contracts.md`

## 核心架构

### 五层架构设计（检索理解链路）

1. **用户查询层** - 负责查询理解与路由
2. **多模态检索层** - 向量检索引擎，支持文本/视觉/音频三种模态
3. **语义理解层** - VLM语义化理解，包含置信度评估与缓存机制
4. **轻量知识图谱层** - 稀疏事件图与实体关系
5. **响应生成层** - 答案合成与证据回显

### 核心策略

- **方案②优先**: 检索→VLM"语义化/结构化"→把结果投喂到任意模型的上下文
- **方案①兜底**: 当语义化结果置信度低时，直接把片段喂给VLM进行细粒度分析
- **轻量知识图谱**: 仅针对Top-K片段做稀疏事件图，不做全量KG提取

## 公共API

### 主要接口

```python
# 视频检索
async def search_videos(
    query: str,
    top_k: int = 50,
    modalities: Optional[List[ModalityType]] = None,
    filters: Optional[SearchFilters] = None
) -> List[VideoSegment]

# 语义化理解
async def understand_segment(
    segment: VideoSegment,
    query_context: Optional[str] = None
) -> UnderstandingResult

# 批量处理
async def batch_understand(
    segments: List[VideoSegment],
    max_concurrent: int = 5
) -> List[UnderstandingResult]
```

## 输入输出契约

### 输入
- 用户查询文本
- 视频文件路径
- 检索参数(top_k, modalities, filters等)

### 输出
- 相关视频片段列表
- 语义化摘要(natural language + structured events)
- 置信度评估
- 证据回显(关键帧/时间戳/实体信息)

## 依赖关系

### 内部依赖
- `modules.memory` - 基础存储接口
- `modules.multimodal_retrieval` - 多模态检索能力
- `modules.semantic_understanding` - VLM语义理解
- `shared/infra` - HTTP客户端、缓存等基础设施

### 外部依赖
- 向量数据库(FAISS/Qdrant)
- 大语言模型(GPT-4V/ Claude等)
- 人脸识别模型(ArcFace)
- ASR/OCR模型

## 数据流向

```mermaid
graph LR
    A[用户查询] --> B[查询理解]
    B --> C[多模态检索]
    C --> D[候选片段]
    D --> E{置信度评估}
    E -->|高| F[语义化理解]
    E -->|低| G[原始分析]
    F --> H[缓存结果]
    G --> I[细粒度分析]
    H --> J[轻量KG]
    I --> J
    J --> K[答案合成]
```

## 缓存策略

- **语义化结果缓存**: TTL=24小时，基于segment_id
- **向量检索缓存**: TTL=1小时，基于query hash
- **人脸特征缓存**: 永久缓存，支持增量更新

## 性能指标

- **检索延迟**: P95 ≤ 700ms (K≤50)
- **召回率**: R@5@tIoU≥0.5 ≥ 0.70
- **存储压缩**: ≥8x压缩比
- **缓存命中率**: ≥60%

## 配置参数

### 向量存储配置
- 维度: 1024
- 压缩比: 16x
- 索引类型: HNSW_PQ

### 置信度配置
- 语义化阈值: 0.75
- 一致性阈值: 0.8
- 不确定性门控: 启用

## 错误处理

### 降级策略
1. VLM语义化失败 → 降级到原始片段分析
2. 向量检索失败 → 降级到顺序扫描
3. 缓存失败 → 直接计算，不影响主流程

### 重试机制
- VLM调用: 最大重试3次，指数退避
- 向量检索: 最大重试2次
- 数据库操作: 最大重试5次

## 监控与可观测性

### 关键指标
- 请求QPS与延迟分布
- 各策略使用比例(语义化vs原始分析)
- 缓存命中率
- 错误率与错误类型分布

### 日志格式
```json
{
  "timestamp": "2025-01-20T10:00:00Z",
  "event": "video_search",
  "module": "video_memory",
  "trace_id": "xxx",
  "query": "用户查询",
  "strategy_used": "semantic_first",
  "processing_time_ms": 650,
  "confidence_level": "high",
  "segments_found": 25
}
```
