# 可观测性规范（Metrics / Tracing / Logging）

## 1. 追踪（OpenTelemetry）
- Trace拓扑：`ingest -> detect -> segment -> store -> event`；
- Span命名：`video.ingest.pull`, `video.detect.scene_cut`, `video.segment.window`, `video.store.manifest`, `video.event.emit`；
- 统一属性：`video_id`, `segment_id`, `source_type`, `codec`, `region`, `algo_version`。
- 采样：默认 10% 抽样，可对错误/高延迟强制保留。

## 2. 指标（Prometheus）
- 命名规范：`<namespace>_<metric>_{labels}`，namespace=`ingest|segment|event|storage`；
- 核心指标：详见主文档 6.2/6.4；所有指标必须包含 `video_id` 或分桶聚合标签（注意基数控制）。
- 直方图桶建议：`segment_latency_ms` 采用 `[50,100,200,400,800,1500,3000]`。

## 3. 日志（结构化）
- 字段：`ts`, `level`, `event`, `module`, `entity`, `verb`, `status`, `latency_ms`, `trace_id`, `video_id`, `segment_id`, `msg`；
- 事件命名：`<module>.<entity>.<verb>`，如 `segment.window.create`；
- 敏感信息：禁止输出访问密钥、原始S3路径的签名参数；
- 关联：日志必须带 `trace_id` 以便回溯。

