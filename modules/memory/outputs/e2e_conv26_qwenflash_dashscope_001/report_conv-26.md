# E2E Report: session_write + retrieval (conv-26)

## Summary
- sample_id: `conv-26`
- queries: `199`
- judge_enabled: `True`
- accuracy: `0.8643`

## Accuracy By Task
- L1: 25/32 (0.7812)
- L2: 33/37 (0.8919)
- L3: 11/13 (0.8462)
- L4: 59/70 (0.8429)
- L5: 44/47 (0.9362)

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=199 p50=3122.40 p90=4736.33 p95=5310.08 p99=6363.48 mean=3679.35
- retrieval_stage_ms: count=199 p50=1040.69 p90=1534.93 p95=1784.24 p99=2550.76 mean=1472.13
- qa_stage_ms: count=199 p50=1981.46 p90=3373.51 p95=4128.79 p99=4879.13 mean=2207.22
- total_stage_ms: count=199 p50=3122.40 p90=4736.33 p95=5310.08 p99=6363.48 mean=3679.35
