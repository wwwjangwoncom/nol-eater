# Kamal / Chenghan

The 50 invalid requests and expected errors are in invalid-input.json. All four kernels returned identical bytes.

Python warm cache, 30 trials per size. Each hit checks the graph and stored result digests. Nearest-rank latency in ms. RSS sampled after calls.

Nodes | p50 | p95 | p99 | max RSS bytes | cache bytes
---|---|---|---|---|---
100 | 1.2763 | 2.0201 | 2.4213 | 25374720 | 7352
1000 | 7.769 | 10.7948 | 12.0269 | 26787840 | 73052
10000 | 27.3803 | 40.3521 | 41.2847 | 34304000 | 739052
50000 | 138.1709 | 172.4075 | 175.4327 | 65056768 | 3739052
