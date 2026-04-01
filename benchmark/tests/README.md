# Benchmark Tests

`benchmark/tests/` 现在按责任边界分层：

- `suites/locomo/`
  - LoCoMo 主套件与 ablation 测试
- `suites/longmemeval/`
  - LongMemEval 套件测试
- `shared/`
  - 被多个入口复用的 runner / adapter / 脚本辅助测试
- `archive/v2/`
  - 归档体系中仍保留价值的回归测试

这样可以同时满足两件事：

- 测试入口仍集中在 `benchmark/tests/`
- 套件边界也不会再混在一起

当前被测试的活跃代码 owner 目录位于 `benchmark/suites/*`。
