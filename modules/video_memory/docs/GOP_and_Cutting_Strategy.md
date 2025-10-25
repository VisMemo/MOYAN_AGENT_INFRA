# GOP/关键帧与切分策略

## 1. 原则
- 固定物理切分（W/S）优先，语义对齐在元数据层表达；
- 若源流GOP不可控，允许软切并进入重编码队列；
- 可控场景建议统一GOP=2s（IDR间隔），便于4s窗口对齐。

## 2. 策略矩阵
- 可控转码：强制IDR间隔=2s，切分点必落在IDR边界或其倍数，降低B帧重排影响；
- 不可控源流：
  - 软切：允许在非IDR处切分，记录 `technical.transcode.queue=true` 以便异步重对齐；
  - 关键帧近似：以最近IDR的距离作为质量评分，暴露为检索排序的一个特征。

## 3. 降级与观测
- 当 `segment_latency_ms` 因等待IDR上升时，触发降级：优先软切，保障 `coverage_rate`；
- 指标：`keyframe_distance_frames`（切分点到最近IDR的帧距）用于质量监控与调参。

