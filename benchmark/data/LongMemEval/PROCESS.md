# PROCESS - LongMemEval data (benchmark/data/LongMemEval)

本目录记录 LongMemEval 数据集相关的本地化与子集抽样流程，确保 benchmark 可复现、可审计。

## Cycle 2025-12-22 — Oracle 子集抽样（200题）

目标：
- 在不跑全量 500 题的前提下，构建一个可复现且分布代表性的 oracle 子集（200 题），用于后续 Memory 写入/检索 benchmark。

实现：
- 新增 `benchmark/data/LongMemEval/make_oracle_subset.py`：
  - 输入：`benchmark/data/LongMemEval/longmemeval_oracle.json`
  - 抽样：按 `question_type` 分层抽样（比例近似保持），并固化 `seed`
  - 输出：
    - 子集 JSON：`longmemeval_oracle.subset_200_seed{seed}.json`（包含 `meta` + `items` 全量字段，便于后续直接写入）
    - 报告 MD：`longmemeval_oracle.subset_200_seed{seed}.md`（用于人工检查分布与源文件 hash）

验证：
- `python -m pytest benchmark/tests/test_longmemeval_subset.py`：覆盖抽样确定性与分布基本性质（无需依赖外部服务/网络）

运行方式：
- 从仓库根目录执行：
  - `python -m benchmark.data.LongMemEval.make_oracle_subset --n 200 --seed 42`

说明：
- 子集 JSON 文件包含 `meta+items`，`items` 保留原始字段（含 `haystack_sessions`），便于后续实验脚本直接写入，无需再去 join 原始数据。
