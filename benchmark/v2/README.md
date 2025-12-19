# Benchmark V2 (TKG-first) — Experimental Pipeline

目标：在不破坏 `benchmark/scripts/*`（V1 LoCoMo → MemoryEntry 图）的前提下，新增一条并行的 **V2 实验管线**：

- **Step2 抽取**：LLM 直接输出 **TKG v1.0 认知层**（`Knowledge`）所需字段（仍保留 `source_turn_ids` 以便可回溯）。
- **Step3 构图**：按 `TKG-Graph-v1.0-Ultimate.md` 生成对话 TKG 主图（`GraphUpsertRequest`）。
- **写入**：`/graph/v0/upsert` 写主图；同时用 `/write` 写入对话 utterance 的向量索引条目（用于 `retrieval(dialog_v1, backend="tkg")`）。
- **评测**：复用 LoCoMo queries，用 Memory 模块高级 API `retrieval(strategy="dialog_v1", backend="tkg")` 跑端到端 QA + J-Score。

注意：V2 是实验路径，允许与 V1 pipeline 共存；默认不修改 V1 的任何脚本与评测口径。

