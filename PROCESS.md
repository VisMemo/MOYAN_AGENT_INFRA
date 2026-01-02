# PROCESS

## 2026-01-02

### 目标
- 补齐 `MOYAN_AGENT_INFRA/开发者API 说明文档.md` 中 Agent SDK 专用接口的请求格式说明，方便 SDK/多语言客户端按契约对接。

### 变更
- 在 “5. API 参考（HTTP）” 增加 `5.18 Agent SDK 专用（Agent Integration）`：
  - `POST /ingest/dialog/v1`：请求体字段表 + Turn Schema + curl 示例
  - `GET /ingest/jobs/{job_id}`：路径参数 + response 示例 + status 枚举
  - `POST /retrieval/dialog/v2`：请求体字段表 + curl 示例
- 修正 “9. 最佳实践：对话接入（Session Write）” 中 `tenant_id` 作为 body 字段的误导：明确 tenant 由 header/token 提供，并补充 `commit_id/cursor.base_turn_id`。

### 测试
- 本次仅更新文档，未执行代码测试。

### 备注
- `commit_id` 为幂等键（同 session 下重复提交返回同 job）；`cursor.base_turn_id` 用于游标对齐（增量写入场景建议填写）。
