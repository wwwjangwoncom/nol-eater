# V3.3 native verified batch hardening — partial completion

**Decision: retain the existing runtime.** The candidate reduced Rust verified-batch wall time, but did not beat the same-work verified Python arm in either independent round. No claim of a native speed win over Python. The candidate is supplied only as a replayable patch, not active code.

## Scope and method

- Public baseline: `94d3d510599e05e7284f246d32aab0e5eca494cc`; exact separate clean checkout.
- Candidate trial: base `d7243076ea03a4400eb0658453859ac7ad312928` with the experimental patch applied locally. Runtime changes are now reverted byte-for-byte.
- Same Windows AMD64 machine, Python 3.13.13, same anonymous synthetic Case0 1,000 records, seed 20261229, pinned fixture + gold.
- Each run used 30 warm rounds per version/backend, rotated/interleaved order, untimed warm-up. End-to-end wall includes the same public batch entry point, row contract checks, independent expected-label/SHA validation, and aggregate hash comparison. A separate instrumented profile measures overlapping components (not additive). No cold startup or fresh unrelated historical data in the table.
- Original 2026-12-30 reference numbers 26.73 ms Python and 29.95 ms Rust are from a previous 5-repeat measurement, not substituted for these 30-repeat results.

## Measured results (ms, lower is better)

| Run | Version/backend | Mean | Median | p95 | p99 |
|---|---|---:|---:|---:|---:|
| 1 | Before Python | 46.997 | 47.016 | 55.151 | 57.126 |
| 1 | Before Rust | 51.908 | 51.656 | 60.908 | 68.617 |
| 1 | Candidate Python | 46.337 | 47.000 | 53.784 | 54.787 |
| 1 | Candidate Rust | 48.252 | 47.600 | 57.723 | 58.156 |
| 2 | Before Python | 47.994 | 48.493 | 58.620 | 58.711 |
| 2 | Before Rust | 55.118 | 55.602 | 64.290 | 72.642 |
| 2 | Candidate Python | 49.278 | 48.509 | 55.392 | 59.700 |
| 2 | Candidate Rust | 49.711 | 50.359 | 56.110 | 62.584 |

Rust candidate median improved by 7.85% and 9.43% vs baseline Rust, but remained respectively 0.601 ms and 1.850 ms slower than candidate Python. Raw values in the JSON receipts; 120,000 verified rows per run, 240,000 across both, 0 mismatches/silent corruptions observed, not a universal correctness proof. Aggregate SHA-256 `6e9c1a5a1a0c77d3cd5889119d2038dc0a07220461d1040a1ce991fa6e068650`. Runtime LLM calls: 0 in these measured deterministic batch runs.

## Bottleneck evidence

Separate 3-batch instrumentation, run 1; numbers are mean per whole batch except read count/bytes. Rows overlap and must not be summed.

| Component | Before Rust | Candidate Rust | Before Python |
|---|---:|---:|---:|
| Checked file reads per batch | 98 | 91 | 74 |
| File bytes read per batch | 2,184,478 | 1,574,122 | 664,788 |
| File read time (ms) | 19.910 | 18.584 | 17.254 |
| Input validation (ms) | 6.208 | 6.251 | 5.854 |
| JSON dumps (ms) | 7.201 | 8.269 | 9.104 |
| JSON loads (ms) | 0.657 | 0.607 | 0.464 |
| SHA constructor/initial data (ms) | 3.754 | 3.474 | 2.767 |
| Native recheck, includes byte reads (ms) | 3.158 | 2.212 | N/A |
| Label encode/validate/FFI inclusive (ms) | 4.229 | 5.317 | N/A |
| In-process ctypes invocation inclusive (ms) | 2.147 | 2.723 | N/A |
| Python tracemalloc peak bytes, one batch | 1,791,350 | 1,792,440 | 1,545,656 |

Same experiment's second instrumentation confirms 98 to 91 file reads and identical byte counts, but file-read elapsed time was variable (19.460 to 22.661 ms); no guaranteed I/O latency reduction. Warm FFI uses no subprocess IPC. Python tracemalloc measures host allocations only; Rust allocator telemetry and native-exclusive kernel cycles were not instrumented. The remaining bottlenecks include repeated pinned automation file reads/hashing, validated marshaling and per-result FFI/serialization overhead, not just Rust arithmetic. Consider a new versioned bulk FFI ABI and a verified immutable session snapshot, retaining end-boundary raw pin/revocation semantics; benchmark both backends fairly before adoption.

## Candidate and tests

The proposed change combined identical outer/inner raw-pin snapshots and collapsed duplicate rechecks at each verification boundary. It retains preflight absence handling, raw-byte comparisons even when canonical LF content remains unchanged, post-execution and post-result-hashing checks, fallback behavior and engine lifetime lock. The private binary and existing reference/source/lock pins were not changed. Actual candidate tests: 3 added targeted boundary tests PASS, 10 existing native batch tests PASS (includes Python/JS CLI and MCP whole-batch, tamper/invalid input/fallback and concurrency).

Because it did not beat Python, `nol.py` and `src/cli/patec_native_dispatch.py` were restored against exact baseline raw SHA. The three candidate-only tests are in the experimental patch, not in the shipped suite. Reverse and forward patch checks both succeeded. Restored hashes:
- `nol.py`: `b886b74d194e2b55d52cca8921418192d03994839faf3afbceca86597beded1e`
- `src/cli/patec_native_dispatch.py`: `b450b8cafa988102c1b0a1781b0e1daf087892645b3de5296924eea2eeeef1c5`

## Reproduce the rejected optimization, safely, in disposable clones

Use Windows AMD64 with Python and pinned native prebuilt; other platforms require local Rust source build and have different timing. Git must be installed. Do not apply the patch to production.

```sh
git clone https://github.com/wwwjangwoncom/nol-eater.git baseline
git -C baseline checkout --detach 94d3d510599e05e7284f246d32aab0e5eca494cc
git clone -b feat/v3.3-hardening https://github.com/wwwjangwoncom/nol-eater.git candidate
cd candidate
git apply --check reports/v33-native-candidate.patch
git apply reports/v33-native-candidate.patch
python -B tests/test_v33_native.py
python -B tests/test_patec_v32_native_batch.py
python -B tools/bench_v33_batch_compare.py --baseline ../baseline --output native-replayed.json
```

The patch may be applied only when the underlying runtime paths still match the base. Expected aggregate SHA as above; exact elapsed times depend on machine/load. The harness refuses an incorrect or dirty baseline, unpinned fixtures, wrong N/rounds, a fallback backend, result mismatches, and overwriting output.

- `reports/v33-native.json`: SHA `7aadc64a3fbc98a7aed1fb73d6518a4cdfa3f1a5a3f6ba2c09f43a5aa8f8937d`
- `reports/v33-native-repeat2.json`: SHA `48ac362b003657aeb90786a5155aee4877d8cf536b983cc59dd7f84e69fb3929`
- `reports/v33-native-candidate.patch`: SHA `735d8c6eb6c13d498a0b5e418b3eeeaa43f394eaad7dbe8ffc34254fc10cbd7f`

## Implementation provenance

An actual Claude Code 2.1.334 subscription CLI request was launched with model alias `opus`, high effort, safe mode and restricted read/edit/write tools; no explicit API keys passed. It was canceled after bounded wait, exit 1, no JSON receipt and no code edits observed. Actual resolved model and token consumption are unconfirmed; do not credit this worker with implementation. The independent benchmark, fallback patch, verification and restoration were completed by the supervising Dot worker. No extra model API call was made for the deterministic benchmark. No claim is made about the interrupted CLI session's model usage or billing.

**Next step:** selective bulk FFI design or safe verified session reuse; only adopt after same-work repeated mean and median beat Python while preserving all existing guarantees.
