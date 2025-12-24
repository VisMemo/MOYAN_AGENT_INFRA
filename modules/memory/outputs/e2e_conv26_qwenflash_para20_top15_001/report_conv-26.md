# E2E Report: session_write + retrieval (conv-26)

## Summary
- sample_id: `conv-26`
- queries: `199`
- judge_enabled: `True`
- accuracy: `0.8392`

## Accuracy By Task
- L1: 24/32 (0.7500)
- L2: 30/37 (0.8108)
- L3: 10/13 (0.7692)
- L4: 58/70 (0.8286)
- L5: 45/47 (0.9574)

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=199 p50=6463.94 p90=10167.98 p95=11507.01 p99=16807.35 mean=6668.20
- retrieval_stage_ms: count=199 p50=834.32 p90=1065.29 p95=1188.74 p99=1510.41 mean=880.59
- qa_stage_ms: count=199 p50=5499.15 p90=9213.05 p95=10428.26 p99=16012.34 mean=5787.61
- total_stage_ms: count=199 p50=6463.94 p90=10167.98 p95=11507.01 p99=16807.35 mean=6668.20
