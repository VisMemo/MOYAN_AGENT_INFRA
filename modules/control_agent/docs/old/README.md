# Control Agent 文档索引（统一版）
> Archived (moved from docs/ on 2025-10-03)

> MOYAN 物理世界智能系统的决策与执行中枢

本索引仅提供导航，权威架构定义见“统一架构”文档。为减少重复，原 01-Overview_Architecture / 02-Data_Flow / 08-Full_Design 已并入统一架构并清理。

## 核心规范（权威）
- 1-Unified_Architecture.md — 顶层架构总览、核心组件、数据流与约束
- appendix-01-Contracts_SSE_and_Tool_Schema.md — 权威契约（SSE 事件与 Tool JSON Schema）

## 深入文档（实现指南）
- 2-Abstract_Layers_and_Project_Structure.md — 分层规范与项目结构、命名与边界
- 3-Agent_Flow_Deep_Dive.md — 节点/组件级流程与多 Agent 编排细节
- 4-Context_Engineering_Deep_Dive.md — 三层防御、模态滑窗、摘要缓存与预算
- 5-Multi_Agent_Cookbook.md — ComposableAgent 插件、工具契约与协作范式
- 6-Integration_Guide.md — Ports 对接（Memory/CAL/Bus/MCP），以 Appendix-01 契约为准
- 7-Sandbox_Security_Guide.md — 沙箱策略、审批矩阵、资源与网络隔离
- 8-Performance_Tuning_Guide.md — 并发/批量/背压/连接池与 SLO 指标

## 调研与对标（Appendix）
- appendix-02-Research_JoyAgent-JDGenie_CN.md — JoyAgent-JDGenie 后端架构调研与对齐建议
- appendix-03-Agent_Tech_Benchmark.md — 技术能力对比与基准建议
- appendix-04-External_Agent_Comparisons.md — Codex 与 UI-TARS 对标与可借鉴清单

## 说明
- 如需总体架构与数据流，请直接阅读 1-Unified_Architecture.md。
- 如发现内容冲突，以“统一架构 + Appendix-01 契约”为准。
