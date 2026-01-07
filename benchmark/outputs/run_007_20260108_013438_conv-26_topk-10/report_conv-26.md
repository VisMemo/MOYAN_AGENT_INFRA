# E2E Report: ingest+execute + retrieval (conv-26)

## Summary
- sample_id: `conv-26`
- queries: `50`
- judge_enabled: `True`
- accuracy: `0.8400`

## Accuracy By Task
- L1: 15/19 (0.7895)
- L2: 21/24 (0.8750)
- L3: 6/7 (0.8571)

## Token Usage Stats
- total.prompt_tokens: sum=63798 avg=1275.96/query p50=1290.00 p99=1359.67
- total.completion_tokens: sum=7148 avg=142.96/query p50=125.00 p99=354.76

## Cost Analysis
- total.cost_usd: n/a
- missing: total=50 embedding=50 llm=50

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=50 p50=1743.61 p90=2865.06 p95=3288.11 p99=4070.38 mean=1900.02
- retrieval_stage_ms: count=50 p50=121.43 p90=225.60 p95=303.72 p99=414.29 mean=146.24
- qa_stage_ms: count=50 p50=1623.46 p90=2731.76 p95=3134.54 p99=3930.87 mean=1753.78
- total_stage_ms: count=50 p50=1743.61 p90=2865.06 p95=3288.11 p99=4070.38 mean=1900.02
- api.entity_route: count=50 p50=0.01 p90=0.01 p95=0.01 p99=0.03 mean=0.01
- api.event_search_graph: count=50 p50=38.74 p90=47.70 p95=48.86 p99=54.75 mean=36.04
- api.event_search_utterance_vec: count=50 p50=30.75 p90=36.46 p95=39.89 p99=71.34 mean=31.03
- api.fact_search: count=50 p50=18.08 p90=21.67 p95=22.14 p99=40.38 mean=19.01
- api.time_route: count=50 p50=0.01 p90=0.01 p95=0.01 p99=0.02 mean=0.01
