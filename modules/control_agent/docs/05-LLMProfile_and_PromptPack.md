# 05. LLMProfile & PromptPack — 模型与提示的解耦

## 5.1 两层控制：提示“软约束” + 编排“硬约束”

- PromptPack（BasePack + ModeOverlay）：指导输出风格/结构与模式差异；不承担安全与跳过阶段的硬约束。
- ModePolicy（代码层）：决定是否调用检索/计划/执行、是否开启工具/并发/确认；以 `tools/tool_choice` 等参数从接口层强制限制模型行为。

## 5.2 BasePack（固定前缀）

- 系统准则、审批/风险策略、工具 schema、结构化日志字段、域公共知识、固定少量示例。
- 字节级稳定；任何动态信息不得进入 BasePack。

## 5.3 ModeOverlay（小差异片）

- simple：请直接解释/汇报，不调用任何工具；输出短结构化答案。
- tool：可使用函数调用；优先产出 1–2 步操作；槽位不足先询问。
- complex：先产出计划 JSON（动作/依赖/确认点），获得确认后再执行；允许阶段小结。

```mermaid
flowchart TD
  BP[BasePack Static] --> OL1[Overlay simple]
  BP --> OL2[Overlay tool]
  BP --> OL3[Overlay complex]
  OL1-->CTX[Messages]
  OL2-->CTX
  OL3-->CTX
```

PromptPack 片段示例

```text
[BasePack]
- Follow safety and approval policy
- Use the provided tool schemas exactly
- Log fields: event, module, entity, verb, trace_id

[Overlay tool]
- You may call functions if needed
- Prefer 1-2 steps
- Ask for missing slots before acting
```

工具开关伪代码

```pseudo
if route=='simple':
  tools = []
  tool_choice = 'none'
else:
  tools = ['DevicePort','MemoryPort']
  tool_choice = 'auto'
```

## 5.4 LLMProfile（模型与参数）

- simple：小模型/低温/短 `max_output_tokens`/`response_format=json`/禁用工具
- tool：FC 稳定性高的模型，中等推理，`tool_choice=auto`，冷启动小
- complex：更强推理/长上下文/可开启 reasoning；严格 JSON schema；步数上限与成本上限

表格参考：

| Field | Type | 示例 | 说明 |
| --- | --- | --- | --- |
| model | string | gpt-4o-mini | 模型名称 |
| temperature | number | 0.2 | 采样温度 |
| max_output_tokens | int | 512 | 最大输出 token |
| response_format | string | json | 响应格式 |
| tool_choice | string | none 或 auto | 工具调用策略 |
| reasoning | bool | false | 是否启用推理模式（若模型支持） |

示例（TOML）：

```toml
[llm_profiles.simple]
model = "gpt-4o-mini"
temperature = 0.2
max_output_tokens = 512
response_format = "json"
tool_choice = "none"

[llm_profiles.tool]
model = "gpt-4o"
temperature = 0.2
max_output_tokens = 1024
response_format = "json"
tool_choice = "auto"

[llm_profiles.complex]
model = "gpt-4.1"
temperature = 0.1
max_output_tokens = 2048
response_format = "json"
tool_choice = "auto"
reasoning = true
```

## 5.5 如何“跳过计划/执行”

- 由 ModePolicy 在编排层直接跳过对应阶段（不调用 planner/executor）；Prompt 仅做风格指导。
- 禁用工具：`tools=None` 或 `tool_choice='none'`，即使提示写错，模型也无法发起工具调用。

Overlay 模板示例：

```text
[Overlay complex]
- Step 1: produce a plan JSON with fields: plan_id, actions[], depends, confirmations
- Step 2: wait for confirmation if required
- Step 3: execute strictly by the plan
```
