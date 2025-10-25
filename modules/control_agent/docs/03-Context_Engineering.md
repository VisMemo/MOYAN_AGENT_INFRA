# 03. Context Engineering — 固定前缀 + 滑动尾部

## 3.1 两区布局

- Prefix（静态、字节级稳定）：系统准则、审批/风险策略、工具 schema、结构化日志字段、域公共知识、少量固定示例。
- Tail（滑动、预算感知）：最近 N 轮摘要、本轮检索“单卡片”、当前用户输入；模板/键序/缩进一致（确定性序列化）。

```mermaid
flowchart TB
  subgraph PrefixStatic
    P1[System Rules]
    P2[Risk Approval Policy]
    P3[Tool Schemas]
    P4[Obs Fields]
    P5[Domain Knowledge]
    P6[Fixed Examples]
  end
  subgraph TailSliding
    T1[Recent Summary]
    T2[Retrieval OneCard]
    T3[Current User Input]
  end
```

示例：检索单卡片模板

```json
{
  "context_card": {
    "sources": ["memory.graph", "vector.search"],
    "time_range": "last_7_days",
    "confidence": 0.82,
    "highlights": [
      "user prefers warm light in living room",
      "night lock routine after 23:00"
    ]
  }
}
```

Tail 组装伪代码

```pseudo
function build_tail(history, policy, retrieval_card, user_input):
  summaries = summarize_last(history, n=policy.tail_history_n)
  tail = []
  tail.append({role:'system', content: render_summaries(summaries)})
  if retrieval_card != null:
    tail.append({role:'system', content: render_card(retrieval_card)})
  tail.append({role:'user', content: user_input})
  return tail
```

## 3.2 检索“单卡片”规范（Tail-only）

- 合并去重为单条：来源/证据/要点列表/置信度/时间范围；长度 300–500 tokens。
- 仅放 Tail，不写入 Prefix；长期背景改用“低频快照 + Epoch 冻结”更新 Prefix（例如每 10 轮或状态显著变化）。

## 3.3 模式差异（Tail 策略）

- simple：`tail_history_n=2–3`，一般不检索；必要时一次卡片
- tool：`tail_history_n=3–4`，槽位/偏好缺失时注入卡片
- complex：`tail_history_n=6–8`，允许阶段小结 + 卡片

## 3.4 KV 复用与确定性

- Prefix 永远静态；不要在前缀加入任何滚动内容（计数/时间戳/随机用语）。
- Tail 采用稳定模板与键序，避免每轮微抖动；检索卡片在服务层一次性汇总后注入。

## 3.5 预算与优先级（实现）

- 滑动窗口（SlidingWindow.apply）对 Tail 历史施加预算：
  - 保留末尾 K 条完整消息（preserve_last_k_full）；
  - 其余按 max_text_chars 预算进行首尾片段压缩（min_compress_chars 下限）或省略；
  - 多模态配额：images/audio 上限裁剪；
  - 发生截断时可选插入 system 提示（add_truncation_notice）。
- 参数：见 WindowConfig（max_text_chars、preserve_last_k_full、min_compress_chars、max_images、max_audio、add_truncation_notice）。
- 注意：预算以字符近似 token，生产可替换为轻量 token 估算器；保持顺序稳定（old→new）。

默认策略与开关
- 默认仅注入 JSON One-Card（文本提示 `"相关记忆:"` 默认关闭）；
- 如需调试/兼容旧断言，可通过 `ContextBuilder.include_textual_memory_hint=True` 临时开启文本提示。

可选 Token 预算（轻量估算）
- WindowConfig 支持 `budget_mode='tokens'` 和 `max_tokens_budget`；
- 以 `token_chars_per_token`（默认 4）将 token 预算换算为字符预算并应用；
- 压缩使用“迭代拟合”确保最终长度不超过预算，必要时硬截断，维持确定性结构。
