# E2E Report: ingest+poll + retrieval (conv-30)

## Summary
- sample_id: `conv-30`
- queries: `105`
- judge_enabled: `True`
- accuracy: `0.8381`

## Accuracy By Task
- L1: 9/11 (0.8182)
- L2: 20/26 (0.7692)
- L4: 35/44 (0.7955)
- L5: 24/24 (1.0000)

## Token Usage Stats
- total.prompt_tokens: sum=172442 avg=1642.30/query p50=1672.00 p99=1791.80
- total.completion_tokens: sum=13040 avg=124.19/query p50=111.00 p99=271.96

## Cost Analysis
- total.cost_usd: n/a
- missing: total=105 embedding=105 llm=105

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=105 p50=1704.25 p90=2829.54 p95=3045.90 p99=4805.56 mean=1891.98
- retrieval_stage_ms: count=105 p50=281.48 p90=611.03 p95=813.99 p99=1242.78 mean=382.02
- qa_stage_ms: count=105 p50=1365.65 p90=2340.54 p95=2640.42 p99=4565.69 mean=1509.96
- total_stage_ms: count=105 p50=1704.25 p90=2829.54 p95=3045.90 p99=4805.56 mean=1891.98
- api.entity_route: count=105 p50=0.02 p90=0.03 p95=0.03 p99=0.04 mean=0.03
- api.event_search_graph: count=105 p50=77.39 p90=88.72 p95=93.07 p99=110.18 mean=78.59
- api.event_search_utterance_vec: count=105 p50=52.63 p90=64.37 p95=67.52 p99=76.27 mean=53.12
- api.fact_search: count=105 p50=44.41 p90=49.30 p95=53.83 p99=62.48 mean=47.59
- api.time_route: count=105 p50=0.02 p90=0.03 p95=0.03 p99=0.05 mean=0.02
