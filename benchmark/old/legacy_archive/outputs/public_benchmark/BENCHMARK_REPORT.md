# MOYAN Public Benchmark Results

Generated: 2025-12-03T14:26:34.397567

## LOCOMO Dataset

- Total Queries: 30
- Completed: 29
- Failed: 1
- **Average J-Score: 21.1%**
- Average Latency: 2914ms

### Performance by Task Level

| Task | Score | Count |
|------|-------|-------|
| L1 | 15.8% | 6 |
| L2 | 28.8% | 6 |
| L3 | 36.0% | 5 |
| L4 | 12.9% | 6 |
| L5 | 14.4% | 6 |

### Comparison with Competitors

| System | J-Score | Temporal |
|--------|---------|----------|
| **MOYAN** | **21.1%** | **12.9%** |
| Mem0 | 56.0% | 48.0% |
| Zep | 52.0% | 45.0% |
| MemGPT | 49.0% | 42.0% |
| GraphRAG | 61.0% | 55.0% |
| LangMem | 47.0% | 40.0% |

## LONGMEMEVAL Dataset

- Total Queries: 30
- Completed: 30
- Failed: 0
- **Average J-Score: 28.2%**
- Average Latency: 3856ms

### Performance by Task Level

| Task | Score | Count |
|------|-------|-------|
| L1 | 43.8% | 8 |
| L2 | 22.9% | 7 |
| L3 | 21.9% | 8 |
| L4 | 22.9% | 7 |

### Comparison with Competitors

| System | J-Score | Temporal |
|--------|---------|----------|
| **MOYAN** | **28.2%** | **22.9%** |
| Mem0 | 58.0% | 45.0% |
| Zep | 55.0% | 43.0% |
| MemGPT | 51.0% | 40.0% |

## Executive Summary

### LOCOMO
- MOYAN achieved **21.1% J-Score**
- Temporal reasoning (L4): **12.9%**
- Knowledge update (L2): **28.8%**

### LONGMEMEVAL
- MOYAN achieved **28.2% J-Score**
- Temporal reasoning (L4): **22.9%**
- Knowledge update (L2): **22.9%**

