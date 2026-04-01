# Memorization Agent

职责
- 监听文件夹的新增媒体文件，判断稳定后触发处理。
- 切片与多模态分析（视觉/语音），构建中间图 VideoGraph。
- 将 VideoGraph 映射为统一记忆条目与关系并写入 Memory 服务。
- 可选 LLM 语义增强与等价候选建议。

开发者入口
- 面向测试与调用方的 service / API / 脚本说明：`开发者API 说明文档.md`
- 模块文档索引：`docs/README.md`

公共 API（从 `modules.memorization_agent` 入口导入）
- `Orchestrator`, `OrchestratorConfig`
- 默认流水线步骤：`step_probe|step_slice|step_vision|step_audio|step_fusion|step_build_graph|step_semantic_enhance|step_write_memory|step_report`

输入/输出契约
- 三键（写入时）：`metadata.user_id[]`、`metadata.memory_domain`、`metadata.run_id`
- 关系类型：`appears_in|said_by|describes|located_in|executed|temporal_next|co_occurs`

配置
- 主配置：`application/config.py::load_memorization_config()` 读取 `config/memorization.config.yaml`
- 处理配置：`application/config.py::get_processing_config()` 读取 `config/processing_config.json`（可用 `MEMA_PROCESSING_CONFIG` 覆盖）
- 语音权重路径：`MEMA_VOICE_MODEL_PATH`
- 可选 Hydra：`USE_HYDRA_CONFIG=1` 时从 `config/hydra/defaults.yaml` 组合（入口 `memorization.yaml`），支持 dotlist override（示例：`USE_HYDRA_CONFIG=1 python -m modules.memorization_agent ... pipeline.concurrency=3`）

分层与依赖
- application → adapters/ops → domain（向下依赖）
- 外部只从包入口导入，避免深层导入。

可观测性
- 轻量指标导出（`/metrics_prom` 在 ops server）与采样日志（可选）。

注意
- 视觉/语音重依赖延迟初始化；失败时优雅降级，不影响主流程。
