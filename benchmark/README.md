# benchmark/

本目录提供一套可复现的评测骨架，用于在同一考场对比 MOYAN 与外部记忆系统（Mem0 / Zep / GraphRAG / 纯向量 RAG 等），覆盖行业公开基准与我们自建的 LifeLog 场景。

## 目标
- **统一数据形态**：将公开基准（LoCoMo / LongMemEval / BAMBOO / InfiniteBench 等）的对话或长文，转换为标准化的 “LifeLog 事件流”。
- **统一接口**：通过适配器为不同系统提供 `ingest_events` / `answer` / `retrieve_raw` 的同一 API。
- **统一判分**：按 `MOYAN_测评标准与方案.md` 中的通用指标层 + MOYAN 优势指标层输出结果，便于直接对比。

## 目录结构
- `configs/`：示例配置（数据路径、适配器、裁判模型等）。
- `adapters/`：系统适配层，定义基类与 MOYAN/竞品适配器，附带一个本地内存 adapter 供自检。
- `datasets/`：外部基准与自定义数据集的来源说明、下载指引。
- `scripts/`：转换与运行脚本（LifeLog 转换器、统一 runner）。
- `sample_data/`：最小可运行样例（事件与查询），便于快速验证闭环。
- `reports/`：评测输出的收敛格式说明。

## 快速开始（离线自检）
使用内置样例与本地 adapter 验证评测闭环，无需外部 LLM/服务：
```bash
python -m benchmark.scripts.runner --config benchmark/configs/sample_local.json
```
> 说明：
> - `sample_local.json` 仅包含 `local_adapter`，避免任何内存兜底之外的依赖；若需 YAML 配置，请确保安装 PyYAML（`uv sync --extra dev`）。
> - 直接执行 `python benchmark/scripts/runner.py ...` 亦可运行，脚本会自动补充包路径。

输出结果会保存在 `benchmark/outputs/`，包含检索候选、答案与离线指标（Exact Match / F1 / 支撑召回）。
- `summary.csv`：跨系统汇总表，便于直接对比或导入 BI 工具。
- 如配置 `output.plot_metrics`（示例：`["exact_match", "f1"]`），会自动生成各基准的指标柱状图 PNG。

## 目标数据集
- **外部基础基准（第 0 层）**：LoCoMo、LongMemEval、BAMBOO、InfiniteBench、LongBench/WildBench（可选）。
- **通用内部基准（第 1 层）**：LifeLog-Bench v1 通用部分（L1-L3，合成/模拟 lifelog）。
- **MOYAN 优势基准（第 2 层）**：LifeLog-Bench v1 高阶部分（L2-L5、身份统一、物理时间轴锚定、否定逻辑、多模态对齐）。
- **结构补充基准**：Literature-TKG-Bench（历史/文学文本转 TKG，用于多跳/因果/否定的结构压测）。

## 评测流程（闭环版）
1) **准备数据**
   - 将外部基准下载到本地，并使用 `scripts/lifelog_converter.py` 转成标准事件 JSONL（或直接使用 `sample_data` 进行冒烟）。
2) **选择系统适配器**
   - MOYAN 适配器：调用 `modules/memory` API（默认提供内存模式占位）。
   - 竞品适配器：Mem0/Zep/GraphRAG；可按需要扩展 adapter 以调用真实服务。
   - 本地适配器：`local_adapter`，用于纯 Python 冒烟与 CI 自检。
3) **运行评测**
   - `python -m benchmark.scripts.runner --config benchmark/configs/sample_local.json`
   - 统一收集：检索候选、最终答案、离线指标（Exact Match/F1/Support Recall/Has Answer）。
4) **报告与对比**
   - `summary.csv` 汇总（基准 × 系统 × 指标）数值；可直接用作绘图或粘贴到报告。
   - 若 `output.plot_metrics` 配置了指标，自动在输出目录生成柱状图。

## 后续填充指引
- 完成 LoCoMo / LongMemEval 的转换脚本，并在 `datasets/README.md` 中记录下载链接与字段映射（已补充获取与转换说明，脚本可直接调用）。
- 为 Mem0 / Zep / GraphRAG 编写适配器，实现真实的 `ingest_events/answer/retrieve_raw`（MOYAN/Mem0/Zep 现已接入 HTTP 调用，需提供 base_url/api_key 配置）。
- 在 `scripts/runner.py` 中可接入 LLM-as-a-judge，复用 `MOYAN_测评标准与方案.md` 定义的指标。
- 为 Literature-TKG-Bench 增加数据与查询用例，侧重多跳/因果/否定。

## 连接真实系统（示例）

在 `configs/live_moyan.json` 提供了一个对接真实 MOYAN/Mem0/Zep 的模版：

```bash
python -m benchmark.scripts.runner --config benchmark/configs/live_moyan.json
```

> 请在运行前：
> - 确保 MOYAN memory HTTP 服务（含 Qdrant/Neo4j）可在 `base_url` 访问。
> - 为 Mem0、Zep 准备可用的 HTTP 端点与 API Key，并在配置中写入。
> - 使用 `datasets/` 下转换好的 JSONL 路径替换配置中的占位路径。
> - 如需自动生成图表，设置 `output.plot_metrics`（如 `['exact_match','f1']`）。
