# 10. Scenarios and Pseudocode — 场景与伪代码

## 10.1 简单查询（simple）

用户：

> 查询客厅灯状态

流程：

```mermaid
flowchart LR
  U[User] --> R[Router simple]
  R --> P[Policies simple]
  P --> C[Context Tail2]
  C --> S[Answer Direct]
```

要点：不启用工具；Tail 取 2 轮摘要；必要时可注入一次检索卡片。

伪代码：

```pseudo
route='simple'
policy = build_mode_policy(route)
messages = build_messages(policy)
return answer_direct(messages)
```

## 10.2 工具调用（tool）

用户：

> 将机械臂移动到安全待机位，并设置末端速度为 0.2 m/s

流程：

```mermaid
flowchart LR
  U[User] --> R[Router tool]
  R --> P[Policies tool]
  P --> C[Context Tail4]
  C --> L[Plan And Risk]
  L --> G[Confirm If Needed]
  G --> X[Execute]
  X --> O[Summarize]
```

伪代码：

```pseudo
route='tool'
policy = build_mode_policy(route)
messages = build_messages(policy)
plan = planner(messages, tools=['DevicePort'])
risk = assess(plan)
if risk.requires_confirmation:
  return awaiting_confirmation(plan, risk)
results = executor(plan, device_port)
return summarize(results, plan)
```

## 10.3 复杂编排（complex）

用户：

> 执行装配任务：抓取零件A→检测定位→拧紧→质检→将数据写入追溯系统

流程：

```mermaid
flowchart LR
  U[User] --> R[Router complex]
  R --> P[Policies complex]
  P --> C[Context Tail8 With Card]
  C --> L[Plan Multi Steps]
  L --> A[Assess Risk]
  A --> G[Multi Confirms]
  G --> X[Execute Per Layer]
  X --> O[Stage Summary And Final]
```

伪代码：

```pseudo
route='complex'
policy = build_mode_policy(route)
messages = build_messages(policy, with_retrieval_card=true)
plan = planner(messages, tools=['DevicePort','MemoryPort'])
risk = assess(plan)
if risk.requires_confirmation:
  return awaiting_confirmation(plan, risk)
results = executor_with_parallel(plan, device_port, concurrency=true)
return finalize(results, plan)
```

## 10.4 模式切换与 Tail 选择

```pseudo
prev='tool'
next='complex'
history = get_history()
tail = select_tail(history, target_mode=next)  # 8 轮摘要
card = retrieve_one_card_if_needed()
messages = prefix + tail + card + user_input
```

> 注：本章所有场景均为“通用智能平台”示例。通过 Gateway/Adapters 可对接任意外部系统（机械臂控制、工业相机、云 API、智能硬件等）。
