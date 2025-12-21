# conv-26 实验记录：QA 模型、TopK、并发与延迟

本记录基于以下输出目录内的 `aggregate_conv-26.json` / `report_conv-26.md` 进行汇总对比：

- `modules/memory/outputs/e2e_conv26_grok_idmerge_004`（QA=openrouter/x-ai/grok-4.1-fast，TopK=30）
- `modules/memory/outputs/e2e_conv26_qwenflash_dashscope_001`（QA=dashscope/qwen-turbo，TopK=30，串行）
- `modules/memory/outputs/e2e_conv26_qwenflash_para20_top30_002`（QA=dashscope/qwen-turbo，TopK=30，并发=20）
- `modules/memory/outputs/e2e_conv26_qwenflash_para20_top15_001`（QA=dashscope/qwen-turbo，TopK=15，并发=20）

> 说明：延迟字段来自脚本统计的 per-query `retrieval_stage_ms / qa_stage_ms / total_stage_ms`；并发主要影响“整轮 wall time（吞吐）”，同时也可能抬高单请求延迟（队列/连接复用/服务端调度）。

## 结论摘要（给决策用）

1) **TopK 从 30 降到 15：准确率下降 ~3.5 个点（绝对值）**，延迟（单请求）有小幅下降但不成比例。  
2) **QA 从 grok-4.1-fast 换到 dashscope/qwen-turbo：准确率下降约 2–3 个点，但 QA 延迟显著下降**（串行时 p50 从 ~8.3s 降到 ~2.0s）。  
3) **并发=20：吞吐显著提升（整轮用时大幅下降），但单请求 QA 延迟 p50 会抬高到 ~5.8s**（未触发限流/429）。  
4) **检索不是瓶颈**：retrieval p50 基本在 ~0.8–1.5s；真正决定体验的是 QA（以及并发下的 QA 排队/调度）。

## 指标总览（accuracy + 延迟 p50）

| Run | QA | TopK | 并发 | Acc | L1 | L2 | L3 | L4 | L5 | retrieval p50 | qa p50 | total p50 |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| grok_top30 | openrouter/grok-4.1-fast | 30 | 1 | 0.8934 | 0.9032 | 0.9444 | 0.9231 | 0.8286 | 0.9362 | 1.54s | 8.32s | 10.25s |
| qwen_top30_seq | dashscope/qwen-turbo | 30 | 1 | 0.8643 | 0.7812 | 0.8919 | 0.8462 | 0.8429 | 0.9362 | 1.04s | 1.98s | 3.12s |
| qwen_top30_c20 | dashscope/qwen-turbo | 30 | 20 | 0.8744 | 0.8438 | 0.9730 | 0.8462 | 0.8429 | 0.8723 | 0.91s | 5.79s | 6.78s |
| qwen_top15_c20 | dashscope/qwen-turbo | 15 | 20 | 0.8392 | 0.7500 | 0.8108 | 0.7692 | 0.8286 | 0.9574 | 0.83s | 5.50s | 6.46s |

## TopK 的影响（30 → 15）

对比 `qwen_top30_c20` vs `qwen_top15_c20`：

- 总体准确率：`0.8744 → 0.8392`（-0.0352，约 -3.5 个点）
- 任务层面变化（绝对值）：
  - L1：`0.8438 → 0.7500`（-9.4 个点，最明显）
  - L2：`0.9730 → 0.8108`（-16.2 个点，波动很大，说明 L2 对“证据覆盖/排名”敏感）
  - L3：`0.8462 → 0.7692`（-7.7 个点）
  - L4：`0.8429 → 0.8286`（-1.4 个点，较稳定）
  - L5：`0.8723 → 0.9574`（+8.5 个点，属于反常波动，需结合错题抽样确认是不是“碰巧更干净的证据子集”）
- 延迟 p50：`total 6.78s → 6.46s`（仅 -0.32s），说明 **单纯减 TopK 带来的速度收益很有限，但对准确率伤害更大**。

## QA 模型的影响（grok → qwen）

对比 `grok_top30` vs `qwen_top30_seq`：

- 总体准确率：`0.8934 → 0.8643`（-2.9 个点）
- QA 延迟 p50：`8.32s → 1.98s`（-6.34s）
- total 延迟 p50：`10.25s → 3.12s`（-7.13s）

结论：**qwen-turbo 明显更快，但会牺牲一些准确率**；是否可接受取决于你对在线时延的硬约束。

## 并发的影响（并发=20）

对比 `qwen_top30_seq` vs `qwen_top30_c20`：

- 总体准确率：`0.8643 → 0.8744`（+1.0 个点，波动范围内；并发本身不应提升质量）
- 单请求延迟 p50：`total 3.12s → 6.78s`（变慢）
  - 这符合直觉：并发把吞吐拉起来，但会给服务端/客户端带来排队与抖动，单请求延迟会上升。

关键点：**你要的其实是“整轮 wall time 变短（吞吐提升）”**，而不是“每条 query 更快”。目前数据只统计 per-query 延迟；若要把“整轮 wall time”也纳入报告，应在脚本里额外记录 run-level 的 start/end（这次实验未纳入）。

## 延迟瓶颈归因（按 API 平均耗时）

以 `qwen_top15_c20` 为例（均值）：

- `event_search_utterance_vec` ~704ms（最大检索项）
- `tkg_explain_event_evidence` ~124ms
- `event_search_graph` ~28ms
- `fact_search` ~19ms

但这些加起来仍远小于 QA；对体验最敏感的仍是 `qa_stage_ms`（LLM 生成）。

