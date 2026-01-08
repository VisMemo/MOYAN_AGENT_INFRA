# E2E Report: ingest+execute + retrieval (conv-26)

## Summary
- sample_id: `conv-26`
- queries: `50`
- judge_enabled: `True`
- accuracy: `0.9000`

## Accuracy By Task
- L1: 17/19 (0.8947)
- L2: 22/24 (0.9167)
- L3: 6/7 (0.8571)

## Token Usage Stats
- total.prompt_tokens: sum=84450 avg=1689.00/query p50=1710.50 p99=1840.82
- total.completion_tokens: sum=7313 avg=146.26/query p50=127.00 p99=298.55

## Cost Analysis
- total.cost_usd: n/a
- missing: total=50 embedding=50 llm=50

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=50 p50=1648.11 p90=2726.95 p95=3050.96 p99=3427.59 mean=1853.32
- retrieval_stage_ms: count=50 p50=123.31 p90=215.64 p95=449.22 p99=578.89 mean=155.94
- qa_stage_ms: count=50 p50=1551.64 p90=2596.44 p95=2925.81 p99=3299.05 mean=1697.38
- total_stage_ms: count=50 p50=1648.11 p90=2726.95 p95=3050.96 p99=3427.59 mean=1853.32
- api.entity_route: count=50 p50=0.01 p90=0.01 p95=0.01 p99=0.01 mean=0.01
- api.event_search_graph: count=50 p50=38.56 p90=48.00 p95=49.42 p99=58.39 mean=35.63
- api.event_search_utterance_vec: count=50 p50=30.67 p90=36.54 p95=38.52 p99=173.07 mean=34.93
- api.fact_search: count=50 p50=18.74 p90=21.88 p95=22.01 p99=26.68 mean=18.81
- api.time_route: count=50 p50=0.01 p90=0.01 p95=0.01 p99=0.01 mean=0.01
