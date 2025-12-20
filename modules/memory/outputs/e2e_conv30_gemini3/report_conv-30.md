# E2E Report: session_write + retrieval (conv-30)

## Summary
- sample_id: `conv-30`
- queries: `105`
- judge_enabled: `True`
- accuracy: `0.6731`

## Accuracy By Task
- L1: 0/11 (0.0000)
- L2: 0/26 (0.0000)
- L4: 0/44 (0.0000)
- L5: 0/24 (0.0000)

## Latency (ms)
- write_total_ms: count=1 p50=93355.82 p90=93355.82 p95=93355.82 p99=93355.82 mean=93355.82
- retrieval_wall_ms: count=105 p50=3289.64 p90=4283.91 p95=5528.35 p99=8299.94 mean=3578.57
- retrieval_stage_ms: count=105 p50=648.64 p90=1139.77 p95=1583.92 p99=2815.45 mean=916.69
- qa_stage_ms: count=105 p50=2430.82 p90=3218.02 p95=3424.79 p99=6822.71 mean=2581.11
- total_stage_ms: count=105 p50=3289.34 p90=4283.58 p95=5527.97 p99=8299.56 mean=3578.22
