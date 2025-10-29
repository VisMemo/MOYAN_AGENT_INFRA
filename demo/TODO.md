# TODO（高优先级在前）

1) 粘贴 NB02 环境与监控
- 将 Experiment/02_System_Performance_Validation.ipynb 的 Path/ENV 设置 cell 粘到 nb02_runner.setup_env_from_nb02。
- 将 SystemPerformanceMonitor 全量粘贴替换 Lite；在 orchestrator 的事件中附带内存/时延指标。

2) 粘贴/对齐 NB02 步骤输出
- 确认 step_audio、step_semantic_enhance 可用性开关；异常时降级而非失败。
- 将 step_build_graph 的统计保存到 ctx["build_graph"]，供 /graph 使用。

3) 前端对接与美化
- 订阅 SSE 并显示时间线（开始/结束/耗时/内存）；进度条联动。
- /graph 联通并绘制简易布局；后续接入 Cytoscape.js/Sigma.js（可选）。
- 对话 /chat 接入 Experiment/04 的 OpenEndedAgent，展示 search trace（<search_query> 标签）。

4) 运行稳定性
- .venv 解释器路径在 README 标注；添加 scripts 启动命令。
- 预检外部依赖（Qdrant/Neo4j/GLM）；无法连接时自动降级或给出提示。

5) 验收用例
- 小样本视频端到端：生成非零节点/边；图谱可渲染；对话可返回。
- 失败路径：无 LLM、无 Neo4j、无 Qdrant；SSE 断线重连。

