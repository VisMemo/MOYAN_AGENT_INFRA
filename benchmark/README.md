# Benchmark

`benchmark/` 现在按“活跃套件 / 日常脚本 / 演示脚本 / 历史归档”来分层。

## 从哪里开始

如果你是日常本地或在线联调：

- 看 [benchmark/scripts/README.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/scripts/README.md)

如果你要看当前活跃套件总入口：

- 看 [benchmark/suites/README.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/suites/README.md)

如果你要跑当前 LoCoMo 主套件：

- 看 [benchmark/suites/locomo/README.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/suites/locomo/README.md)

如果你要跑 LoCoMo 检索消融：

- 看 [benchmark/suites/locomo/ablation/README.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/suites/locomo/ablation/README.md)

如果你要跑 LongMemEval：

- 看 [benchmark/suites/longmemeval/README.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/suites/longmemeval/README.md)

如果你要做产品体验演示：

- 看 [benchmark/suites/showcase/README.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/suites/showcase/README.md)

如果你要追历史版本：

- 看 [benchmark/archive/README.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/archive/README.md)

## 当前结构

- `scripts/`
  - 稳定保留的日常 operator toolkit
- `shared/`
  - 活跃公共能力，如 `adapters` 和 `evaluation`
- `suites/`
  - 当前活跃套件与体验入口
- `archive/`
  - `old` / `v2` / 历史产物
- `docs/`
  - 架构盘点与重组设计文档

## 设计约束

- `benchmark/scripts` 保持原位，不迁走
- `locomo_ablation` 的规范位置是 `benchmark/suites/locomo/ablation`
- `adapters` / `evaluation` 的规范位置是 `benchmark/shared`
- 已冻结体系统一进入 `benchmark/archive`
