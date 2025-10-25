# 附录 01：统一 SSE 事件 Schema 与 Tool 参数 JSON Schema（权威契约）
> Archived (moved from docs/ on 2025-10-03)

本附录为 MOYAN Control Agent 的战术层契约落地版本，面向前后端联调、工具治理与可观测对齐。

## A.1 SSE 事件 Schema（建议）

通用字段（所有事件必带）：
- `requestId: string`（会话/流水标识）
- `traceId: string`（全链路追踪ID，贯穿 controller→agent→tool→外部）
- `eventId: string`（单事件递增ID，便于去重/回放）
- `timestamp: number`（毫秒）
- `stepId?: string`（可选，绑定到有界DAG/状态机的步骤）
- `run_id?: string`（可选，记忆/产物关联ID）
- `user_id?: string`（可选，三键之一）
- `memory_domain?: string`（可选，三键之一）
- `messageType: enum{plan,plan_thought,task,task_summary,tool_thought,tool_result,browser,code,html,markdown,ppt,file,knowledge,deep_search,data_analysis,agent_stream,result,error}`
- `isFinal: boolean`（是否最终一次）

分支负载（按 messageType 选择）：
- `plan_thought`: `{ planThought: string }`
- `plan`: `{ plan: { title?: string, stages?: string[], steps: string[], stepStatus?: string[], notes?: string[] } }`
- `task`: `{ task: string }`
- `task_summary`: `{ taskSummary: string, resultMap?: object }`
- `tool_thought`: `{ toolThought: string }`
- `tool_result`: `{ toolResult: { toolName: string, toolParam: object, toolOutput: string|object } }`
- `browser|code|html|markdown|ppt|file|knowledge|deep_search|data_analysis`: `{ resultMap: object, agentType?: string }`
- `agent_stream`: `{ result: string }`
- `result`: `{ result: string, resultMap?: object }`
- `error`: `{ code: string, message: string, cause?: string }`

备注：resultMap 建议统一包含 `files?: [{ fileName, domainUrl, mime?: string, size?: number }]`，便于前端统一渲染与下载。

示例（建议事件）：

```json
{
  "requestId": "r-001",
  "traceId": "t-abc",
  "eventId": "e-023",
  "timestamp": 1730412345123,
  "stepId": "nl2sql-1",
  "messageType": "tool_result",
  "isFinal": false,
  "toolResult": {"toolName": "nl2sql", "toolParam": {"query": "..."}, "toolOutput": {"sql": "..."}},
  "files": [{"fileName": "分析报告.html", "domainUrl": "http://...", "mime": "text/html"}]
}
```

## A.2 Tool 参数 JSON Schema（建议）

以 report_tool 与 deep_search_tool 为例：

```json
{
  "$schema": "https://json-schema.org/draft/2020-12/schema",
  "type": "object",
  "properties": {
    "report_tool": {
      "type": "object",
      "properties": {
        "fileType": {"enum": ["html", "markdown", "ppt"]},
        "fileName": {"type": "string", "minLength": 1},
        "fileDescription": {"type": "string"},
        "task": {"type": "string", "minLength": 1},
        "templateType": {"type": "string"}
      },
      "required": ["fileType", "fileName", "task"]
    },
    "deep_search_tool": {
      "type": "object",
      "properties": {
        "query": {"type": "string", "minLength": 1},
        "page_count": {"type": "integer", "minimum": 1, "maximum": 10},
        "src_config": {"type": "object"}
      },
      "required": ["query"]
    }
  }
}
```

Code Interpreter 建议以 `task` 为核心参数，并限制文件扩展名白名单与大小上限（与沙箱策略联动）。

## A.3 错误码与降级矩阵（建议）

- `TOOL_TIMEOUT` → 重试（幂等）→ 切换备选工具 → 回退纯文本回答
- `LLM_RATE_LIMIT` → 指数退避 → 切换模型 → 降级模板回答
- `MEMORY_PORT_UNAVAILABLE` → 跳过记忆回填 → 继续主流程
- `FILE_TOO_LARGE` → 截断/分块 → 引导异步或用户干预

## A.4 可靠性配置（示例对照表）

- HTTP 调用：timeout/retry/backoff/circuit/bulkhead（基于 Resilience4j）
- 指标：controller/agent/tool/http（p50/p95/error_rate/qps）；trace：controller→agent→tool→外部
- SSE：心跳间隔、最大静默时间、背压聚合阈值、自动重连策略

## A.5 安全与沙箱（建议）

- Code Interpreter：
  - 资源限额：CPU/内存/时长（如 2 vCPU/1GB/60s）
  - 文件：可读写目录白名单、扩展名白名单（.csv/.xlsx/.md/.txt/.html），单文件大小上限（如 5MB）
  - 网络：默认禁止外网，必要时列入 allowlist
  - 审计：保存代码片段/输入输出摘要与产物清单（含 run_id）
