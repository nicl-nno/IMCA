# Final consistency-policy comparison

## Scope

This analysis combines retrieval metrics and semantic evaluation for the same 27 selected HaluMem `Memory Conflict` error cases.

The subset is intentionally biased toward cases where flat BM25 retrieves benchmark reference evidence and strict temporal filtering misses it. Therefore these numbers must not be interpreted as benchmark-wide accuracy.

Semantic judgments were produced by `perplexity/pplx-decider-v1.3:free` after representative validation against Jev.

## Combined results

| Policy | Hit@5 | Recall@5 | Out-of-slice cases | Ref evidence | Answer inferable | Relevant OOS | Harmful OOS | True conflict | Temporal update |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| `flat_bm25` | 100.0% | 82.7% | 27/27 | 24/27 | 20/27 | 23/27 | 4/27 | 5/27 | 4/27 |
| `strict_temporal` | 0.0% | 0.0% | 0/27 | 2/27 | 11/27 | 0/27 | 0/27 | 1/27 | 3/27 |
| `query_aware` | 44.4% | 33.3% | 17/27 | 12/27 | 17/27 | 15/27 | 2/27 | 3/27 | 7/27 |
| `transition_aware` | 11.1% | 11.1% | 15/27 | 5/27 | 13/27 | 9/27 | 6/27 | 1/27 | 5/27 |
| `before_aware` | 3.7% | 3.7% | 1/27 | 3/27 | 10/27 | 0/27 | 1/27 | 2/27 | 2/27 |

## Interpretation

- `flat_bm25` maximizes evidence recovery on this selected subset, but also exposes every case to out-of-slice information and includes harmful historical evidence.
- `strict_temporal` eliminates out-of-slice retrieval, but loses most benchmark reference evidence on the selected error cases.
- `query_aware` provides the strongest observed trade-off among the temporal-aware policies: it recovers substantially more evidence and enables more answers than strict filtering, while semantic evaluation marks relatively few cases as harmful.
- `transition_aware` is more restrictive in evidence recovery but does not achieve a lower harmful-out-of-slice count than `query_aware`.
- `before_aware` is the most conservative adaptive variant, but its evidence recovery is limited.

These results support the hypothesis that temporal retrieval should depend on query type rather than apply one global filtering rule.
