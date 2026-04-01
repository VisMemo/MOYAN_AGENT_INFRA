# LongMemEval Benchmark

`benchmark/suites/longmemeval/` 是当前活跃的 LongMemEval 套件目录。

主要入口：

- `prepare_data.py`
  - 数据准备与规范化
- `build_sampled_subsets.py`
  - 子集采样工具
- `run_e2e.py`
  - 端到端 benchmark 入口

这个目录和 `benchmark/suites/locomo/` 是并列的活跃 suite，不依赖 `benchmark/scripts` 的老 step 流水线。

如果你只是想快速检查服务是否可用，仍然优先使用：

- [benchmark/scripts/README.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/scripts/README.md)
