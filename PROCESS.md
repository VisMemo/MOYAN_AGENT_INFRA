# PROCESS

## 2026-01-29

### 顶层 TODO List（阶段总览）
1. Phase 0/0.5（词表与归一化）
   - 数据驱动扩展词表，完成覆盖率/uncategorized 门槛验证
2. Phase 1（Schema 与索引补齐）
   - Event 新字段落库与向量 payload 过滤链路打通
3. Phase 2（抽取增强）
   - topic/tags/keywords 抽取与归一化异步化
4. Phase 3（State 更新链）
   - StateKey/幂等/乱序分档与事务写入
5. Phase 4（语义 API）
   - explain/topic-timeline/relations/quotes/entity-profile/time-since/temporal-stats + feedback + prompt-compile
6. Phase 5（评估）
   - 召回/污染率/证据覆盖率基线与门槛验证
7. Phase 6（对外文档）
   - SDK 与开发者 API 文档同步

### 本轮目标（Phase 1 起步）
- 打通 Event 结构化字段 → Qdrant filter → SearchFilters 传递链路。
- 交付最小单测与过程记录（Memory 模块 PROCESS.md）。

### 测试
- 计划新增单测（Qdrant filter 新字段映射），执行后补录结果。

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
