# 安全与数据治理

## 1. 存储命名与分区
- 媒体：`s3://{bucket}/videos/{video_id}/{algo_version}/{segment_id}.mp4`
- 音频：`s3://{bucket}/audio/{video_id}/{algo_version}/{segment_id}.wav`
- 清单：`s3://{bucket}/manifests/{video_id}/{algo_version}/{segment_id}.json`
- 分区：按 `video_id` 前缀与日期分区，便于生命周期管理。

## 2. 加密与访问控制
- 服务器端加密：SSE-KMS，KMS密钥按环境分离；
- 访问：最小权限IAM策略，读/写分离；
- 传输：强制TLS，禁止明文凭据。

## 3. 生命周期与合规
- 生命周期：热存储30天 -> 低频90天 -> 归档365天；
- 哈希校验：`technical.sha256` 覆盖媒体与清单；
- 审计：所有下载与删除操作写入审计日志，保留至少180天。

## 4. 隐私与脱敏
- OCR/ASR文本如包含PII，入库前做脱敏（邮箱/手机号/身份证脱敏规则）；
- 日志中禁止记录PII明文；
- 访问审计对PII查询需额外审批。

