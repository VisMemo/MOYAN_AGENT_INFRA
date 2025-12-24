# E2E Report: session_write + retrieval (conv-26)

## Summary
- sample_id: `conv-26`
- queries: `199`
- judge_enabled: `True`
- accuracy: `0.8744`

## Accuracy By Task
- L1: 27/32 (0.8438)
- L2: 36/37 (0.9730)
- L3: 11/13 (0.8462)
- L4: 59/70 (0.8429)
- L5: 41/47 (0.8723)

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=199 p50=6778.01 p90=12047.14 p95=13124.02 p99=17601.30 mean=7305.25
- retrieval_stage_ms: count=199 p50=910.75 p90=1155.91 p95=1230.90 p99=1783.77 mean=965.52
- qa_stage_ms: count=199 p50=5794.86 p90=11113.00 p95=12156.41 p99=16656.31 mean=6339.73
- total_stage_ms: count=199 p50=6778.01 p90=12047.14 p95=13124.02 p99=17601.30 mean=7305.25
