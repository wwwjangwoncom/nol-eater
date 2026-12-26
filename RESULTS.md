# 03b replay receipt

```text
Grader SHA-256 16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208
NOL_TASK/verified_56.txt present
03b | linux x64 Node v24.24.0 | 7 examples | 12 warm trials
Full vs Targeted vs Restore (median ms) 246.29 / 94.75 / 5.66
Full/Targeted 2.60x | Full/Restore 43.52x | proofs matched
Silent bug blocked | 300/400 ticks, 100% cleared -> NOL_INCOMPLETE_TICKS
Trace localization | 25/25 | maxProbes 5 | undo true
Native isolation | SKIP (native binary absent)
Local replay | additional LLM calls 0 | paid API $0 | measured token savings unknown
Archive only | Node medians (ms) 322.32 / 101.82 / 5.33 | WebView2 sample (ms) 636.7 / 173.1 / 5.6
MODEL ASSUMPTION (price/1M tokens, source date) | $1/1M | illustrative 2026-12-26 | 1000 assumed avoided = $0.001 (unmeasured)
```

PASS 25 slots, 72 equivalent, 300 covered, 301 and 400 correctly rejected

Only trusted in-memory examples. Ratios use unrounded medians. The archive is historical. No invoice comparison. See [limits](README.md) and [samples](results.json).
