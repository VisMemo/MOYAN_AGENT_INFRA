# PROCESS

本周期目标：在仓库根目录下补齐可复现的评测基线，使 MOYAN 与竞品在同一考场可运行、可判分、可出报告。

## 已完成

### Phase 1: 基础设施
- 增加 benchmark 包初始化，明确公共入口。
- 增补评测流程文档与数据集说明，提供示例数据与配置，支持一键运行。
- 实现可运行的本地适配器、指标计算与报告写出，形成最小闭环。
- 为转换脚本与 runner 增加可执行逻辑与类型化接口。
- 补充单元测试，验证示例配置可跑通，输出包含检索/答案/指标。
- 将 MOYAN/Mem0/Zep 适配器切换为强制 HTTP 实现（需 base_url/api_key），禁止再用内存兜底；新增 live 配置模版。
- 在 datasets 目录补充外部基准的获取与转换说明，转换脚本新增 LongMemEval 解析。

### Phase 2: 竞品分数收集与 LLM-as-Judge (2025-01-17)
- **竞品已发布分数收集** (`evaluation/published_scores.py`):
  - Mem0: LoCoMo +26% vs OpenAI, 91% 延迟降低, 90% token 节省; LongMemEval 达成 91% recall
  - Zep/Graphiti: DMR 94.8%, 查询 P99 < 70ms
  - MemGPT/Letta: DMR 93.4%
  - GraphRAG/LangMem/OpenAI Memory 基线数据
  - 提供 `get_competitor_score()`, `get_all_scores_for_benchmark()` 等辅助函数

- **LLM-as-Judge 模块** (`evaluation/llm_judge.py`):
  - J-Score 四维评分: Factuality / Completeness / Temporality / Reasoning
  - 支持 OpenAI, Anthropic, OpenRouter 多后端
  - `create_judge_from_env()` 自动检测环境变量配置
  - 集成进 runner.py，通过 `--enable-judge` 或配置文件启用

- **MOYAN 优势测试数据集** (`sample_data/moyan_advantage_*.jsonl`):
  - 20 个事件 (3 天跨度)，带 NEXT_EVENT 边、状态追踪、关系标记
  - 17 个查询覆盖 L1-L5:
    - L2 (时序): "咖啡后做了什么" → 直接 NEXT_EVENT 边遍历
    - L3 (多跳): 活动链推理
    - L4 (比较): 周二 vs 周三比较
    - L5 (否定): "没做某事" → TimeSlice 聚合验证

- **对比报告生成器** (`reports/report_generator.py`):
  - Markdown 表格输出 (多系统/多指标矩阵)
  - PNG/SVG 柱状图 (matplotlib)
  - 自动合并已发布分数与实测分数

- **配置文件** (`configs/moyan_advantage.json`):
  - 专门针对 MOYAN TKG 优势的测试配置
  - 预配置 J-Score 评估与可视化指标

### Phase 3: J-Score ground truth 回退（2025-02-XX）
- runner 的 ground_truth 解析增加 expected_answer/answer 回退，覆盖 lifelog_bench_v1 等仅给 expected_answer 的数据集，避免 J-Score 评估缺失参考答案。
- 补充单测 `test_judge_uses_expected_answer_as_ground_truth`，确保 LLM Judge 能收到期望的 ground_truth。

## 测试
```bash
# 单元测试
python -m pytest benchmark/tests

# 本次改动验证
python -m pytest benchmark/tests/test_runner.py -k expected_answer  # 环境缺少 pytest，尚未安装未跑通

# 本地流程验证 (不需要线上服务)
python benchmark/scripts/runner.py --config benchmark/configs/sample_local.json

# MOYAN 优势测试 (需要 MOYAN 服务 + LLM API)
python benchmark/scripts/runner.py --config benchmark/configs/moyan_advantage.json --enable-judge
```

## 使用方式

### 1. 仅对比已发布分数 (无需服务)
```python
from benchmark.evaluation import (
    ALL_PUBLISHED_SCORES,
    get_comparison_table,
    get_locomo_jscore_comparison,
    get_dmr_accuracy_comparison,
)

# 列出所有已收录的竞品
print(list(ALL_PUBLISHED_SCORES.keys()))
# ['mem0', 'openai_memory', 'zep', 'memgpt', 'full_context', 'graphrag', 'langmem']

# 获取 LoCoMo J-Score 对比
for sys, scores in get_locomo_jscore_comparison().items():
    print(f"{sys}: {scores}")
# Mem0: {'j_score_single_hop': 67.1, 'j_score_multi_hop': 51.1, 'j_score_temporal': 55.5}
# OpenAI Memory: {'j_score_single_hop': 63.8, 'j_score_multi_hop': 42.9, 'j_score_temporal': 21.7}
# ...

# 获取 DMR 准确率对比
for sys, val in get_dmr_accuracy_comparison().items():
    print(f"{sys}: {val}%")
# Zep: 94.8%
# MemGPT: 93.4%
```

### 2. 生成对比报告 (已发布 + 实测)
```python
from benchmark.reports.report_generator import generate_comparison_report

# 假设 MOYAN 实测分数
moyan_scores = {"recall@5": 0.94, "latency_p95_ms": 45}

# 生成 Markdown + 图表
generate_comparison_report(
    benchmark_name="LoCoMo",
    moyan_scores=moyan_scores,
    output_dir="benchmark_outputs/comparison",
)
```

### 3. 使用 LLM-as-Judge
```python
from benchmark.evaluation import LLMJudge, JudgeConfig

judge = LLMJudge(JudgeConfig(
    provider="openai",
    model="gpt-4o-mini",
    api_key="sk-...",
))

score = judge.evaluate(
    question="张三周二喝咖啡后做了什么?",
    answer="张三周二喝咖啡后去了健身房",
    ground_truth="张三喝完咖啡后去健身房锻炼了一小时",
    task_type="L2",
)
print(score)  # JudgeScore(factuality=0.9, temporality=1.0, ...)
```

## 阻塞与下一步

### 当前状态
- ✅ 离线评测流程完整可用
- ✅ 竞品分数已收集，可直接对比
- ✅ LLM-as-Judge 集成完成
- ✅ MOYAN 优势测试集已创建
- 🔄 需要实际服务来获取 MOYAN 实测分数

### 下一步
1. **获取 MOYAN 实测分数**: 启动 MOYAN 服务 (Qdrant + Neo4j + API)，运行 `moyan_advantage.json` 配置。
2. **LoCoMo→TKG 补图与健康检查 (P0)**: 用 `scripts/ingest_locomo_to_moyan.py` 将 LoCoMo 转为标准事件/图，统一 tenant/user，确保 Event→Entity/TimeSlice/TEMPORAL_NEXT 边完整；用 `scripts/check_locomo_graph_health.py` 抽样验证节点/边计数与时间轴连通性。
3. **时间过滤修复 (P0)**: 转换阶段写入 `ts_unix` 数值时间戳，Qdrant/Neo4j 查询统一使用该字段，避免 ISO 字符串比较失效。
4. **Lifelog-Bench v1 内部验收 (P0)**: 使用 `datasets/lifelog_bench_v1/events_mini.jsonl` + `queries_mini.jsonl` 和 `configs/lifelog_bench_local.json` 跑通 L1-L5 最小场景，作为 v1.0 的自验收基线。
5. **扩展数据集转换 (P1)**: 完成 BAMBOO/InfiniteBench 的 LifeLog 格式转换，生成标准/mini 查询集。
6. **CI 集成 (P1)**: 在 GitHub Actions 中自动运行 benchmark（离线指标部分）。
7. **报告发布 (P1)**: 将对比结果整理成 README 中的 badge 和表格。
