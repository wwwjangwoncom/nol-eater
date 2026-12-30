# V3.3 local I/O proof

Verdict: PASS

Result SHA-256: e53c1de08b09fd96eb3ab0ce8bd383698ae5edae60b0a9077c568cdfd8f35980

| Fault | Isolated | Recovery | Silent corruption |
|---|---|---|---:|
| timeout | yes | corrected original read verified | 0 |
| http_429 | yes | corrected original read verified | 0 |
| http_500 | yes | corrected original read verified | 0 |
| malformed_json | yes | corrected original read verified | 0 |
| partial_http | yes | corrected original read verified | 0 |
| schema_drift | yes | corrected original read verified | 0 |
| partial_file | yes | corrected original file verified | 0 |
| unknown_effect | yes | HOLD, operator reconciliation required | 0 |

## Discovery Tax (exact ID lookup)

N=10000; 100 queries x 10 rounds.
- Graph build: 8.921600 ms
- First selective execution after priming: 4.115700 ms
- Warm selective execution: 0.017400 ms
- indexed_exact_100_lookup_ms median: 0.055950 ms
- linear_exact_100_lookup_ms median: 21.019950 ms
- Full actual wall time: 1029.807 ms
- Runtime LLM calls: 0

## Limits

- Synthetic loopback HTTP and temporary local files only.
- Schema/HTTP validation is an explicit fixture adapter; not generic platform interception.
- UNKNOWN transaction is intentionally not automatically repaired; other retries restore the original validated fixture, not a changed payload.
- Discovery measures exact graph IDs on generated 10K graph, not semantic search.
- Timings vary by CPU, filesystem, scheduler and environment.
