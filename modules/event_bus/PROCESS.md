# PROCESS: Cycle 1 — 基础设施对齐与可测性

目标
- 将事件总线模块与项目架构强制规定对齐：显式公共入口、单测覆盖、职责说明。

变更
- `__init__.py` 显式导出 `bus`，稳定公共 API。
- 新增 `README.md`：职责、API、契约与边界说明。
- 新增单测 `tests/test_bus.py`：覆盖订阅/发布/清理与异常吞吐行为。

测试结果
- 单元测试设计为纯内存、无外部依赖，可独立运行：
  - 入口：`pytest modules/event_bus/tests/test_bus.py -q`
  - 预期：2 通过，0 失败。

评估
- 符合分层与副作用管理：仅作为共享基础设施；领域层需经服务层注入 `publish`。
- 兼容性：未修改现有调用路径（`from modules.event_bus import bus as event_bus`），遵守 Never break userspace。

后续计划（建议）
- 若需要生产级消息语义：引入外部 MQ 适配器于 `shared/infra` 或各模块 `adapters/`，并在 README 标注重试/背压/死信策略。
