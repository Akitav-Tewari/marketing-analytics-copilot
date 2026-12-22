# Evaluation summary

Generated 2026-12-22T23:44:41.

| Configuration | Model | Accuracy | b2b_marketing | olist_funnel | Cost per question (USD) | Median latency (s) |
|---|---|---|---|---|---|---|
| baseline-haiku | claude-haiku-4-5-20251001 | 38% (23/60) | 23% | 53% | 0.0030 | 3.2 |
| copilot-haiku | claude-haiku-4-5-20251001 | 85% (51/60) | 87% | 83% | 0.0029 | 3.9 |
| baseline-sonnet | claude-sonnet-5 | 43% (26/60) | 23% | 63% | 0.0046 | 3.6 |
| copilot-sonnet | claude-sonnet-5 | 97% (58/60) | 100% | 93% | 0.0063 | 3.7 |

Accuracy by question category:

| Configuration | definition | join | multi_step | simple | time | unanswerable |
|---|---|---|---|---|---|---|
| baseline-haiku | 25% | 8% | 25% | 67% | 30% | 100% |
| copilot-haiku | 75% | 92% | 62% | 100% | 90% | 83% |
| baseline-sonnet | 25% | 17% | 25% | 67% | 50% | 100% |
| copilot-sonnet | 92% | 100% | 100% | 100% | 100% | 83% |
