# benchmark/

本目录提供一套可复现的评测骨架，用于在同一考场对比 MOYAN 与外部记忆系统（Mem0 / Zep / GraphRAG / 纯向量 RAG 等），覆盖行业公开基准与我们自建的 LifeLog 场景。

## 目标
- **统一数据形态**：将公开基准（LoCoMo / LongMemEval / BAMBOO / InfiniteBench 等）的对话或长文，转换为标准化的 “LifeLog 事件流”。
- **统一接口**：通过适配器为不同系统提供 `ingest_events` / `answer` / `retrieve_raw` 的同一 API。
- **统一判分**：按 `MOYAN_测评标准与方案.md` 中的通用指标层 + MOYAN 优势指标层输出结果，便于直接对比。

## 目录结构
- `configs/`：示例配置（数据路径、适配器、裁判模型等）。
- `adapters/`：系统适配层，定义基类与 MOYAN 适配器示例。
- `datasets/`：外部基准与自定义数据集的来源说明、下载指引。
- `scripts/`：转换与运行脚本骨架（LifeLog 转换器、统一 runner）。
- `reports/`：评测输出的收敛格式说明。

## 目标数据集
- **外部基础基准（第 0 层）**：LoCoMo、LongMemEval、BAMBOO、InfiniteBench、LongBench/WildBench（可选）。
- **通用内部基准（第 1 层）**：LifeLog-Bench v1 通用部分（L1-L3，合成/模拟 lifelog）。
- **MOYAN 优势基准（第 2 层）**：LifeLog-Bench v1 高阶部分（L2-L5、身份统一、物理时间轴锚定、否定逻辑、多模态对齐）。
- **结构补充基准**：Literature-TKG-Bench（历史/文学文本转 TKG，用于多跳/因果/否定的结构压测）。

## 评测流程（骨架）
1) **准备数据**  
   - 将外部基准下载到本地，并使用 `scripts/lifelog_converter.py` 转成标准事件 JSONL（LifeLog schema）。  
   - 内部基准直接使用我们合成/模拟的事件文件。
2) **选择系统适配器**  
   - MOYAN 适配器：调用 `modules/memory` API；  
   - 竞品适配器：按各自 SDK/HTTP 方式实现（占位在 `adapters/`）。
3) **运行评测**  
   - `scripts/runner.py --config configs/example_config.yaml`  
   - 统一收集：检索候选、最终答案、LLM 裁判分（J-Factuality/J-Completeness/J-Temporality/J-Reasoning）、Latency、Token、成本。
4) **报告与对比**  
   - 输出到 `reports/`：通用指标表 + MOYAN 优势指标表 + 成本/延迟曲线。

## 后续填充指引
- 完成 LoCoMo / LongMemEval 的转换脚本，并在 `datasets/README.md` 中记录下载链接与字段映射。
- 为 Mem0 / Zep / GraphRAG 编写适配器，实现真实的 `ingest_events/answer/retrieve_raw`。
- 在 `scripts/runner.py` 中补全裁判（LLM-as-a-judge）调用与指标计算，复用 `MOYAN_测评标准与方案.md` 定义的指标。
- 为 Literature-TKG-Bench 增加数据与查询用例，侧重多跳/因果/否定。
