# Scripts

`benchmark/scripts/` 是保留在根层的日常 operator toolkit。

它的定位不是 suite core，而是：

- 本地 smoke / sanity check
- 在线 HTTP E2E 联调
- 老的分步 pipeline
- 结果分析与诊断辅助

常用入口：

- `e2e_http_benchmark.py`
  - 最常用的本地 / 在线端到端检查入口
- `analyze_benchmark.py`
  - 分析 `results_*.jsonl`
- `run_pipeline.sh`
  - 老的 Step1-Step5 串行封装
- `step1_convert_events.py` ... `step5_run_benchmark.py`
  - 老分步流水线

如果你要跑当前 LoCoMo 主套件，优先看：

- [benchmark/suites/locomo/README.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/suites/locomo/README.md)

如果你要跑产品演示脚本，优先看：

- [benchmark/suites/showcase/README.md](/Users/zhaoxiang/工作/MOYAN/MOYAN_AGENT_INFRA/benchmark/suites/showcase/README.md)
