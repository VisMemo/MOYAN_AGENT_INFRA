Demo 概览

目标
- 基于 Experiment/02 与 Experiment/04 的已验证流程，提供“上传/URL → 处理进度 → 知识图谱 → 对话”的最小可用演示。
- 不修改原有算法实现，只做封装与编排。

结构
- backend/ FastAPI 最薄 API：作业创建、进度/SSE、图谱快照、（可选）对话。
- frontend/ 最小 UI：上传/URL、进度时间线、图谱面板、对话面板（后续渐进增强）。

运行前置
- 依赖沿用当前虚拟环境（.venv）。
- 外部服务：Qdrant、Neo4j（与 Experiment/02 一致），GLM Key 可保持 Notebook 原值（本地演示用）。

注意
- 切勿在此模块内改动 modules/ 与 Experiment/ 内部算法文件；仅做调用与粘贴（从 Notebook 抽取）

