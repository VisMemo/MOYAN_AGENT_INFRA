# 视频输入 → 时间链表 + 稀疏事件图架构设计

> **目标**：构建视频处理流水线，将直播/点播视频转换为时间链表结构，并提取稀疏事件图，为多模态AI分析提供标准化输入。

## 1. 系统概述

### 1.1 核心目标

本系统将视频流处理为结构化的时间序列数据，主要目标包括：

- **视频规范化处理**：将不同来源的视频（RTSP/HLS/MP4）统一处理为标准片段
- **时间链表构建**：生成连续、重叠的时间片段，确保语义完整性
- **稀疏事件提取**：识别关键事件点，构建事件图谱
- **多模态就绪**：为视觉、语音、文本分析提供标准化输入

### 1.2 技术指标

| 指标 | 目标值 | 说明 |
|------|--------|------|
| 段落覆盖率 | ≥ 99.5% | 时间轴无空洞覆盖 |
| 重叠精度误差 | ≤ 40ms | 时间边界精确度 |
| 源流重连成功率 | ≥ 99% | 断线自动恢复 |
| 分段失败率 | ≤ 0.2% | 处理稳定性 |
| 单节点吞吐量 | ≥ 30路1080p@25fps | 处理能力 |

## 2. 系统架构

### 2.1 整体架构图

```mermaid
flowchart TD
    subgraph "输入层 Input Layer"
        A1[RTSP流] --> I[视频接入器]
        A2[HLS流] --> I
        A3[MP4文件] --> I
    end

    subgraph "处理层 Processing Layer"
        I --> B[缓冲与重试模块]
        B --> C[场景检测器]
        C --> D[分段器]
        D --> E[关键帧提取器]
        D --> F[音频分割器]
        D --> G[清单构建器]
    end

    subgraph "存储层 Storage Layer"
        E --> H[(对象存储<br/>视频片段)]
        F --> H
        G --> I1[(元数据存储<br/>Segment Manifest)]
        G --> J[事件总线<br/>Kafka]
    end

    subgraph "输出层 Output Layer"
        J --> K[多模态编码器]
        I1 --> L[时间链表索引]
        K --> M[稀疏事件图]
        L --> N[语义检索接口]
        M --> N
    end
```

### 2.2 数据流时序图

```mermaid
sequenceDiagram
    participant S as 视频源
    participant I as 接入器
    participant D as 检测器
    participant Seg as 分段器
    participant St as 存储
    participant E as 事件总线

    loop 持续处理
        S->>I: 视频帧流
        I->>I: 缓冲&校准
        I->>D: 场景分析
        D->>D: 检测切分点
        D->>Seg: 切分信号
        Seg->>Seg: 生成2-4s片段
        Seg->>St: 存储片段+元数据
        St->>E: 发布segments.created事件
    end
```

## 3. 核心模块设计

### 3.1 视频接入器 (Video Ingestor)

**职责**：统一接入多种视频源，提供稳定的帧流输出

**关键特性**：
- 支持RTSP/HLS/MP4三种主流格式
- 自动重连机制，最大重试8次
- 时间戳校准，PTSNTP同步
- 缓冲区管理，防止数据丢失

**配置参数**：
```yaml
ingestor:
  input:
    type: hls  # hls | rtsp | file
    uri: "https://example.com/stream.m3u8"
    timeout_ms: 5000
  buffer:
    size_frames: 300  # 12秒@25fps
    max_delay_ms: 200
  retry:
    backoff_ms: 500
    max_retries: 8
    exponential_backoff: true
  clock:
    pts_align: true
    ntp_drift_tolerance_ms: 50
```

### 3.2 场景检测器 (Scene Detector)

**职责**：识别场景变化，为分段提供语义边界

**检测方法**：
1. **直方图差异法**：计算帧间颜色直方图变化
2. **光流分析法**：检测运动向量突变
3. **混合方法**：结合多种特征，提高准确性
4. **深度学习模型**：可选的高精度检测

**检测流程**：
```mermaid
flowchart LR
    A[输入帧] --> B[特征提取]
    B --> C[直方图计算]
    B --> D[光流计算]
    C --> E[差异度量]
    D --> E
    E --> F[阈值判断]
    F --> G{场景变化?}
    G -->|是| H[标记切分点]
    G -->|否| I[继续处理]
    H --> J[对齐到窗口边界]
    I --> A
```

### 3.3 分段器 (Segmenter)

**职责**：将视频切分为标准化的重叠片段

**分段策略（规范性定义）**：
- 固定窗口长度 `W=4.0s`（默认）
- 固定步长 `S=2.0s`（50%重叠）
- 邻接关系不变量：`t_start[i+1] = t_start[i] + S`，`t_end[i] = t_start[i] + W`
- 覆盖不变量：观测时间轴内无空洞（允许≤40ms抖动，视为对齐误差而非空洞）
- 对齐策略：场景边界仅用于“语义对齐元数据”，不改变物理切分；必要时通过“补洞/扩展”在元数据层表达

**分段算法（规范）**：
```
参数：W=4.0, S=2.0
规范：t_start[i+1] = t_start[i] + S, t_end[i] = t_start[i] + W

时间锚定：以对齐后的观测时间轴（NTP对齐后）为准；
若源流存在PTS回退/重连：执行“时间轴修复”（补洞或邻段扩展），并在Manifest中记录 repair 标志与原因。
```

## 4. 数据模型

### 4.1 Segment Manifest 标准格式（规范性示例）

```json
{
  "video_id": "vid_abc123",
  "segment_id": "seg_000145",
  "source_uri": "https://example.com/stream.m3u8",
  "media": {
    "video_uri": "s3://video-bucket/videos/vid_abc123/seg_000145.mp4",
    "audio_uri": "s3://video-bucket/videos/vid_abc123/seg_000145.wav",
    "keyframes_uri": "s3://video-bucket/keyframes/vid_abc123/seg_000145.json"
  },
  "timing": {
    "t_start": 375.200,
    "t_end": 379.200,
    "duration_sec": 4.0,
    "fps": 25.0,
    "keyframes_sec": [375.2, 377.2, 379.2]
  },
  "metadata": {
    "scene_boundary": true,
    "prev_segment_id": "seg_000144",
    "next_segment_id": "seg_000146",
    "overlap_with_prev_sec": 2.000,
    "repair": {"applied": false, "reason": null},
    "shot_type": "close_up",
    "motion_level": "medium"
  },
  "technical": {
    "sha256": "f0c3a1b2...9a",
    "bytes": 3145728,
    "algo_version": "seg.v1.W4S2",
    "transcode": {
      "video": {"codec": "h264", "crf": 23, "gop": 25},
      "audio": {"codec": "aac", "rate_hz": 16000, "channels": 1}
    }
  },
  "status": "READY",
  "created_at": "2025-03-14T09:12:33Z",
  "trace_id": "tr_5f6e7d8c..."
}
```

### 4.2 事件消息格式

#### segments.created 事件
```json
{
  "event": "segments.created",
  "version": "1.0",
  "timestamp": "2025-03-14T09:12:33.456Z",
  "video_id": "vid_abc123",
  "segment_id": "seg_000145",
  "timing": {
    "t_start": 375.2,
    "t_end": 381.6,
    "duration_sec": 6.4
  },
  "uris": {
    "media": "s3://video-bucket/videos/vid_abc123/seg_000145.mp4",
    "manifest": "s3://video-bucket/manifests/vid_abc123/seg_000145.json"
  },
  "metadata": {
    "scene_boundary": true,
    "processing_latency_ms": 1240,
    "source_quality": "high"
  },
  "trace_id": "tr_5f6e7d8c..."
}
```

## 5. API接口设计

### 5.1 RESTful API

#### 提交点播文件
```http
POST /v1/ingest/file
Content-Type: application/json

{
  "uri": "s3://raw-bucket/input/video.mp4",
  "video_id": "vid_abc123",
  "options": {
    "scene_cut": true,
    "window_sec": 4.0,
    "hop_sec": 2.0,
    "priority": "normal"
  }
}

HTTP/1.1 202 Accepted
{
  "job_id": "job_8f3a2b1c",
  "status": "accepted",
  "estimated_duration_sec": 1800,
  "trace_id": "tr_5f6e7d8c..."
}
```

#### 查询分段结果
```http
GET /v1/videos/{video_id}/segments?from=0&to=540&status=READY

HTTP/1.1 200 OK
{
  "video_id": "vid_abc123",
  "total_segments": 145,
  "segments": [
    {
      "segment_id": "seg_000145",
      "t_start": 375.2,
      "t_end": 381.6,
      "media_uri": "s3://.../seg_000145.mp4",
      "manifest_uri": "s3://.../seg_000145.json",
      "scene_boundary": true,
      "status": "READY"
    }
  ],
  "paging": {
    "page": 1,
    "page_size": 50,
    "total_pages": 3
  }
}
```

#### 下载片段
```http
GET /v1/segments/{segment_id}

HTTP/1.1 302 Found
Location: s3://video-bucket/videos/vid_abc123/seg_000145.mp4
```

### 5.2 检索接口（预集成）

#### 片段级语义检索
```http
POST /v1/retriever/search
Content-Type: application/json

{
  "query": "蓝衣男子在东侧围栏做了什么？",
  "time_filter": {
    "from": "2025-03-01T00:00:00Z",
    "to": "2025-03-14T23:59:59Z"
  },
  "filters": {
    "scene_types": ["outdoor", "fence"],
    "motion_levels": ["low", "medium"]
  },
  "k": 200,
  "use_modalities": ["video", "asr", "ocr"],
  "ranking": "semantic_relevance"
}

HTTP/1.1 200 OK
{
  "query_id": "q_9f3a2b1c",
  "total_results": 187,
  "results": [
    {
      "segment_id": "seg_000145",
      "video_id": "vid_abc123",
      "t_start": 375.2,
      "t_end": 381.6,
      "relevance_score": 0.92,
      "summary": "一名穿蓝色上衣的男子在东侧围栏处停留，与工作人员交谈",
      "keyframes": [375.2, 379.2],
      "entities": ["蓝衣男子", "东侧围栏", "工作人员"],
      "actions": ["交谈", "停留"]
    }
  ]
}
```

## 6. 质量保证与监控

### 6.1 关键质量指标

| 指标类别 | 指标名称 | 目标值 | 监控方式 |
|----------|----------|--------|----------|
| 时序完整性 | 段落覆盖率 | ≥ 99.5% | 时序分析 |
|  | 重叠精度误差 | ≤ 40ms | 时间戳对比 |
| 稳定性 | 源流重连成功率 | ≥ 99% | 连接状态监控 |
|  | 分段失败率 | ≤ 0.2% | 错误日志统计 |
| 性能 | 单节点吞吐量 | ≥ 30路1080p | 资源使用监控 |
|  | 端到端延迟 | P95 < 1500ms | 延迟追踪 |

### 6.2 Prometheus监控指标

```yaml
# 业务指标
ingest_videos_active: 当前处理的视频流数量
ingest_segments_total: 总分段数量
ingest_segments_duration_seconds: 分段处理耗时
ingest_scene_cuts_total: 场景切分次数
ingest_retry_count: 重试次数

# 技术指标
ingest_lag_ms: 输入延迟
segment_latency_ms: 分段处理延迟
gap_seconds: 时间间隔
event_emit_qps: 事件发送速率
segment_coverage_rate: 覆盖率（见定义）

# 错误指标
ingest_errors_total: 错误总数
storage_errors_total: 存储错误数
event_bus_errors_total: 事件总线错误数
```

### 6.3 告警规则

```yaml
groups:
  - name: video_ingest_alerts
    rules:
      - alert: CriticalGapDetected
        expr: gap_seconds > 0.5
        for: 30s
        labels:
          severity: critical
        annotations:
          summary: "检测到严重的时间间隔"

      - alert: HighSegmentLatency
        expr: histogram_quantile(0.95, segment_latency_ms) > 1500
        for: 2m
        labels:
          severity: major
        annotations:
          summary: "分段处理延迟过高"

      - alert: LowSegmentCoverage
        expr: segment_coverage_rate < 0.995
        for: 1m
        labels:
          severity: major
        annotations:
          summary: "分段覆盖率低于目标值"
```

### 6.4 指标口径（规范性定义）

- 覆盖率 coverage_rate：在滚动窗口 `T`（默认60s）内，时间链表覆盖时长 `covered(T)` 与观测时长 `|T|` 之比。
  - 观测时间轴以NTP对齐后的时间为准。
  - 容忍小于等于40ms的对齐误差不计入空洞；其余计入 gap_seconds。
  - 导出方式：`segment_coverage_rate{video_id}`，每10s更新一次，值为最近60s窗口的覆盖率。
- gap_seconds：最近`T`内累计的非覆盖区间秒数（扣除≤40ms误差）。
- segment_latency_ms：从切分信号发出到Manifest持久化完成的直方图。

## 7. 部署与运维

### 7.1 资源需求

| 组件 | CPU | 内存 | 存储 | 网络 |
|------|-----|------|------|------|
| 接入器 | 2核 | 4GB | 100GB SSD | 1Gbps |
| 检测器 | 4核 | 8GB | 200GB SSD | 1Gbps |
| 分段器 | 8核 | 16GB | 500GB SSD | 10Gbps |

**硬件加速建议**：
- GPU：NVIDIA T4或更高（用于深度学习场景检测）
- 硬件编码：支持NVENC/QSV的CPU或GPU

### 7.2 Kubernetes部署配置

```yaml
apiVersion: apps/v1
kind: Deployment
metadata:
  name: video-segmenter
spec:
  replicas: 3
  selector:
    matchLabels:
      app: video-segmenter
  template:
    metadata:
      labels:
        app: video-segmenter
    spec:
      containers:
      - name: segmenter
        image: video-processor:latest
        resources:
          requests:
            cpu: 2000m
            memory: 4Gi
          limits:
            cpu: 8000m
            memory: 16Gi
            nvidia.com/gpu: 1
        env:
        - name: KAFKA_BROKERS
          value: "kafka:9092"
        - name: S3_BUCKET
          value: "video-bucket"
        volumeMounts:
        - name: temp-storage
          mountPath: /tmp/video
      volumes:
      - name: temp-storage
        emptyDir:
          sizeLimit: 100Gi
---
apiVersion: autoscaling/v2
kind: HorizontalPodAutoscaler
metadata:
  name: video-segmenter-hpa
spec:
  scaleTargetRef:
    apiVersion: apps/v1
    kind: Deployment
    name: video-segmenter
  minReplicas: 2
  maxReplicas: 10
  metrics:
  - type: External
    external:
      metric:
        name: ingest_lag_ms
      target:
        type: Value
        value: "500"
```

## 8. 常见问题与解决方案

### 8.1 时间同步问题

**问题**：不同视频源时间戳不一致，导致时间轴错乱

**解决方案**：
```python
class TimeSync:
    def __init__(self, ntp_tolerance_ms=50):
        self.ntp_tolerance = ntp_tolerance_ms
        self.pts_offset = 0

    def align_timestamp(self, pts, ntp_time):
        """PTS与NTP时间对齐"""
        drift = abs(pts - ntp_time * 1000)
        if drift > self.ntp_tolerance:
            # 重新计算偏移量
            self.pts_offset = ntp_time * 1000 - pts
        return pts + self.pts_offset
```

### 8.2 场景检测过敏

**问题**：场景检测过于敏感，产生过多切分点

**解决方案**：
```yaml
scene_detection:
  adaptive_threshold:
    enable: true
    base_threshold: 0.55
    adjustment_factor: 0.1
    min_scene_duration_sec: 2.0
  flicker_suppression:
    enable: true
    window_frames: 5
    max_fluctuations: 2
```

### 8.3 音视频同步

**问题**：处理过程中音视频不同步

**解决方案**：
```python
class AVSync:
    def __init__(self):
        self.audio_buffer = AudioBuffer(max_size=4096)
        self.video_pts_base = None
        self.audio_pts_base = None

    def sync_streams(self, video_frame, audio_frame):
        """音视频流同步"""
        if self.video_pts_base is None:
            self.video_pts_base = video_frame.pts
            self.audio_pts_base = audio_frame.pts

        video_offset = video_frame.pts - self.video_pts_base
        audio_offset = audio_frame.pts - self.audio_pts_base

        # 计算同步偏移
        sync_offset = video_offset - audio_offset
        if abs(sync_offset) > 40:  # 40ms容忍度
            # 调整音频缓冲区
            self.adjust_audio_buffer(sync_offset)
```

## 9. 验收测试用例

### 9.1 功能测试

#### TC-001: 文件输入完整流程
```
前置条件：90分钟MP4文件已准备
测试步骤：
1. 提交文件处理请求
2. 监控处理进度
3. 验证分段完整性
4. 检查场景切分准确性

预期结果：
- 生成连续覆盖的4s/2s片段
- 场景边界与镜头对齐
- 覆盖率100%，无时间空洞
```

#### TC-002: 流媒体输入稳定性
```
前置条件：HLS直播流，模拟1%丢包
测试步骤：
1. 启动流媒体接入
2. 模拟网络抖动和丢包
3. 监控自动重连
4. 验证数据完整性

预期结果：
- 覆盖率≥99.5%
- gap_seconds=0
- 重连成功率≥99%
```

#### TC-003: 并发处理性能
```
前置条件：20路1080p@25fps视频流
测试步骤：
1. 并发启动20路处理
2. 监控系统资源使用
3. 测量端到端延迟
4. 验证处理稳定性

预期结果：
- CPU使用率<75%
- 端到端延迟P95<1500ms
- 无内存泄漏
```

### 9.2 集成测试

#### TC-004: 端到端检索链路
```
测试步骤：
1. 完成视频分段处理
2. 执行语义检索查询
3. 验证检索结果准确性
4. 测试时序过滤功能

预期结果：
- 检索响应时间<2s
- 结果相关性评分>0.8
- 时序过滤准确
```

## 10. 下一步开发计划

### 10.1 立即执行（Phase 1）

1. **基础流水线搭建**
   - [ ] 实现视频接入器（支持HLS/RTSP/MP4）
   - [ ] 开发场景检测模块
   - [ ] 构建分段器核心逻辑
   - [ ] 建立对象存储和事件总线连接

2. **数据模型实现**
   - [ ] 定义Segment Manifest数据结构
   - [ ] 实现事件消息格式
   - [ ] 建立元数据索引机制

3. **API接口开发**
   - [ ] 实现文件提交接口
   - [ ] 开发分段查询接口
   - [ ] 构建状态监控端点

### 10.2 增强功能（Phase 2）

1. **多模态处理集成**
   - [ ] 视觉特征提取接口
   - [ ] 语音识别处理链路
   - [ ] OCR文字识别集成

2. **智能检索能力**
   - [ ] 语义相似度计算
   - [ ] 时序模式匹配
   - [ ] 跨模态关联分析

3. **性能优化**
   - [ ] 硬件加速集成
   - [ ] 分布式处理支持
   - [ ] 缓存策略优化

### 10.3 长期规划（Phase 3）

1. **AI增强功能**
   - [ ] 智能场景理解
   - [ ] 行为模式识别
   - [ ] 异常事件检测

2. **规模化部署**
   - [ ] 多区域部署支持
   - [ ] 弹性伸缩机制
   - [ ] 灾备恢复方案

---

**附录**：相关文档和模板代码仓库结构将在后续实现阶段提供。
