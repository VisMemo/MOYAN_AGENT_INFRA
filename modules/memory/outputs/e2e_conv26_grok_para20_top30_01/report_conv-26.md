# E2E Report: session_write + retrieval (conv-26)

## Summary
- sample_id: `conv-26`
- queries: `199`
- judge_enabled: `True`
- accuracy: `0.9347`

## Accuracy By Task
- L1: 30/32 (0.9375)
- L2: 36/37 (0.9730)
- L3: 12/13 (0.9231)
- L4: 61/70 (0.8714)
- L5: 47/47 (1.0000)

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=199 p50=8600.19 p90=14419.09 p95=17249.06 p99=20469.70 mean=9537.90
- retrieval_stage_ms: count=199 p50=1193.82 p90=1447.71 p95=1508.33 p99=1713.42 mean=1208.06
- qa_stage_ms: count=199 p50=7394.36 p90=13351.41 p95=16187.07 p99=19413.25 mean=8329.84
- total_stage_ms: count=199 p50=8600.19 p90=14419.09 p95=17249.06 p99=20469.70 mean=9537.90
