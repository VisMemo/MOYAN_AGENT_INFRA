# API 契约（v1）

目标：为实现阶段提供稳定的外部接口定义与错误语义，确保客户端不受内部实现变更影响。

## 1. 提交点播文件
- `POST /v1/ingest/file`
- 请求体：
```json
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
```
- 响应：202 Accepted，`job_id`、`trace_id`。
- 错误：400 参数错误；409 重复提交（同 `video_id` 正在处理中）；5xx 服务器错误。

## 2. 查询分段
- `GET /v1/videos/{video_id}/segments?from=0&to=540&status=READY`
- 语义：`from/to` 为秒，闭区间；支持分页与状态过滤。

## 3. 获取片段
- `GET /v1/segments/{segment_id}` -> 302 临时重定向到对象存储；
- Headers：`Cache-Control` 按生命周期策略设置。

## 4. 事件订阅
- 主题：`segments.created`（versioned: `1.0`）；
- 载荷：见主文档 4.2；
- 决策：事件作为“事实”不可回滚，必要时以 `segments.corrected` 进行修正并引用原 `trace_id`。

## 5. 错误码规范
- 4xx：`INVALID_ARGUMENT`/`ALREADY_EXISTS`/`NOT_FOUND`；
- 5xx：`INTERNAL`/`UNAVAILABLE`/`DEADLINE_EXCEEDED`；
- 结构：`{ code, message, details, trace_id }`。

