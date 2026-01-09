# E2E Report: ingest+poll + retrieval (conv-30)

## Summary
- sample_id: `conv-30`
- queries: `105`
- judge_enabled: `True`
- accuracy: `0.8476`

## Accuracy By Task
- L1: 10/11 (0.9091)
- L2: 21/26 (0.8077)
- L4: 34/44 (0.7727)
- L5: 24/24 (1.0000)

## Token Usage Stats
- total.prompt_tokens: sum=172442 avg=1642.30/query p50=1672.00 p99=1791.80
- total.completion_tokens: sum=13065 avg=124.43/query p50=108.00 p99=322.68

## Cost Analysis
- total.cost_usd: n/a
- missing: total=105 embedding=105 llm=105

## Latency (ms)
- write_total_ms: count=1 p50=0.00 p90=0.00 p95=0.00 p99=0.00 mean=0.00
- retrieval_wall_ms: count=105 p50=10752.45 p90=13973.13 p95=14581.09 p99=15522.80 mean=10902.09
- retrieval_stage_ms: count=105 p50=9039.38 p90=11577.10 p95=12927.09 p99=13296.11 mean=9336.51
- qa_stage_ms: count=105 p50=1364.28 p90=2423.44 p95=2952.30 p99=3572.51 mean=1565.58
- total_stage_ms: count=105 p50=10752.45 p90=13973.13 p95=14581.09 p99=15522.80 mean=10902.09
- api.entity_route: count=105 p50=0.02 p90=0.03 p95=0.03 p99=0.04 mean=0.03
- api.event_search_graph: count=105 p50=75.46 p90=84.69 p95=88.11 p99=168.68 mean=80.02
- api.event_search_utterance_vec: count=105 p50=614.98 p90=986.22 p95=1128.70 p99=1501.86 mean=717.77
- api.fact_search: count=105 p50=43.59 p90=46.37 p95=49.08 p99=51.84 mean=44.01
- api.time_route: count=105 p50=0.02 p90=0.03 p95=0.03 p99=0.09 mean=0.02
