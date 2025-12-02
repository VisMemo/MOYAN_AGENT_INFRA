# reports/

输出规范（建议）：

- `*_results.json`：按 `bench_name__system.json` 命名，包含每个查询的检索结果、答案。
- `metrics.csv`：汇总指标（Recall@k、Answer F1、J-Score 子项、P50/P95 Latency、Token Efficiency、Tenant Isolation、Identity-Link F1、Time Normalization Error、Negative Logic Accuracy 等）。
- `plots/`：可选，存放延迟/成本曲线与对比柱状图。

落地建议：
- 在 `scripts/runner.py` 基础上补充指标计算与裁判调用，将结果写入上述文件。
- 报告模板可复用 `MOYAN_测评标准与方案.md` 中的两层结构：通用指标对比 + MOYAN 优势指标对比。
