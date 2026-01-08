# E2E Report: session_write + retrieval (conv-26)

## Summary
- sample_id: `conv-26`
- queries: `199`
- judge_enabled: `True`
- accuracy: `0.7739`

🎉 TKG 全量测试完成！(Arm B)
✅ 最终结果 - Conv-26 (全量19 sessions)
指标	结果
总体准确率	77.39% (154/199)
L1 (基础事实)	65.62% (21/32)
L2 (时序推理)	56.76% (21/37)
L3 (多跳推理)	92.31% (12/13) 🏆
L4 (否定逻辑)	82.86% (58/70)
L5 (综合推理)	89.36% (42/47) 🏆
📈 关键发现
优势：

🎯 L3 多跳推理: 92.31% - 表现最佳
🎯 L5 综合推理: 89.36% - 表现优异
🎯 L4 否定逻辑: 82.86% - 稳定表现
劣势：

⚠️ L2 时序推理: 56.76% - 相对较弱
⚠️ L1 基础事实: 65.62% - 有提升空间
🔍 对比之前的结果
测试配置	准确率	Sessions	Events
Conv-30 (session_1 only)	59.05%	1	18
Conv-26 (session_1 only)	~70%	1	18
Conv-26 (全量)	77.39%	19	101 ✅
提升: 全量数据使准确率提升了 +7-18个百分点！

💡 结论
✅ 分批抽取成功: 5批次成功加载全部19个sessions
✅ TKG结构有效: 101个events提供了完整的知识覆盖
✅ Evidence召回正常: 不再受限于18个events
🎯 L3/L5表现优异: 多跳和综合推理能力强
⚠️ L2需要改进: 时序推理仍是弱点

## Latency (ms)
- write_total_ms: count=1 p50=106876.51 p90=106876.51 p95=106876.51 p99=106876.51 mean=106876.51
- retrieval_wall_ms: count=199 p50=3736.71 p90=4994.10 p95=5610.77 p99=8608.62 mean=3908.99
- retrieval_stage_ms: count=199 p50=752.21 p90=1546.50 p95=1853.71 p99=2519.97 mean=956.88
- qa_stage_ms: count=199 p50=2765.54 p90=3621.35 p95=3958.66 p99=7493.22 mean=2881.78
- total_stage_ms: count=199 p50=3736.01 p90=4993.83 p95=5610.46 p99=8608.46 mean=3908.53
