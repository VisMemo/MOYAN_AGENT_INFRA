# PROCESS

本周期目标：在仓库根目录下补齐可复现的评测基线，使 MOYAN 与竞品在同一考场可运行、可判分、可出报告。

## 已完成
- 增加 benchmark 包初始化，明确公共入口。
- 增补评测流程文档与数据集说明，提供示例数据与配置，支持一键运行。
- 实现可运行的本地适配器、指标计算与报告写出，形成最小闭环。
- 为转换脚本与 runner 增加可执行逻辑与类型化接口。
- 补充单元测试，验证示例配置可跑通，输出包含检索/答案/指标。
- 将 MOYAN/Mem0/Zep 适配器切换为强制 HTTP 实现（需 base_url/api_key），禁止再用内存兜底；新增 live 配置模版。
- 在 datasets 目录补充外部基准的获取与转换说明，转换脚本新增 LongMemEval 解析。

## 测试
- `python -m pytest benchmark/tests`

## 阻塞与下一步
- 当前未能跑出真实指标：缺少可访问的 MOYAN（含 Qdrant/Neo4j）、Mem0、Zep 线上实例及对应 base_url/api_key/集合名称，LLM 裁判所需的模型密钥也未配置。
- Runner 仍可用 `sample_local.json` 本地验证流程，但要获取实测分数必须提供上述真实依赖后再次运行（可用 `benchmark/configs/live_moyan.json` 作为模版）。
- 后续需完成：
  1) 在具备可连通的服务与 LLM 裁判密钥的环境下执行端到端 benchmark，收集延迟/成本与完整指标并生成对比图。
  2) 扩展转换脚本对 BAMBOO/InfiniteBench 等数据集的映射，并补充查询集。
  3) 完善报告生成与可视化，将多系统跑分绘制对比。

