# Control 模块

目的
- 处理用户请求（文本/语音），执行：检索→规划→确认→执行（MCP）→回写/编辑记忆。

主要入口
 - application/agent.py（ControlAgent.run）
 - 依赖：modules/memory（MemoryPort）、modules/cal_gateway（DevicePort）

输出
- 执行结果、回写的版本号、供 UI/语音播报的响应文本。

配置
- 默认配置：`config/control_agent.yaml`（YAML/TOML/JSON 皆可通过 ConfigManager 加载）。
- 可选 Hydra：`USE_HYDRA_CONFIG=1` 时从 `config/hydra/defaults.yaml` 组合，支持 dotlist override，仍返回 `ControlAgentConfig`（plain dict 字段）。
