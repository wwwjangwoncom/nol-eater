# V3.2 measured performance (release candidate)

Source: `4fb4a9719b139ceb0ca92d8bde72d5e700eda9f3`. Baseline: `efe37be186e6010648e173c7a1cedf0db937c4aa` (byte-identical prior V3.1 runtime and synthetic fixture files). Geometry planner baseline is public `c0539dbf803005da9cce8789d57559150e3b99a4`. These are actual local serial runs with fixed denominators, not projections. The full evidence is [serial-measurements.json](serial-measurements.json), SHA-256 `20679c4c7b9927651415d79e2dbffba7f959097a23d6456223d500260ff443e9`.

| Same-boundary operation | N, repeats | Before p50 | After p50 |
|---|---:|---:|---:|
| Deep DAG plan + init | 5,000 × 5 | 1184.2211 ms | 7.4598 ms |
| Wide graph warm leaf-only re-execution | 10,000 × 25 | 1.0397 ms | 0.0065 ms |
| Geometry planner | 10,000 × 5 | 1030.6125 ms | 11.1180 ms |
| Native verification batch (per-row → batch pin audit) | 1,000 × 5 | 517.1335 ms | 29.9522 ms |
| Recovery reuse, empty approved policy | 10,000 × 5 | 420.7339 ms | 96.5905 ms |
| Recovery reuse, existing locks | 10,000 × 5 | 439.0391 ms | 353.8751 ms |
| Recovery plan + relock | 10,000 × 5 | 548.9471 ms | 407.8353 ms |
| Browser wide graph, warm | 10,000 × 5 | 807.59 ms | 280.82 ms |
| Fresh browser navigation to ready, desktop | 5 runs | 186.49 ms | 158.02 ms |
| Fresh browser navigation to ready, mobile emulation | 5 runs | 179.18 ms | 160.38 ms |

Native batch SHA `6e9c1a5a1a0c77d3cd5889119d2038dc0a07220461d1040a1ce991fa6e068650`, zero corruption. Verified Python batch was **26.7271 ms**, faster than Rust 29.9522 ms for this fixture; the prior hash-only Python path was 10.3873 ms and does less audit work. No universal Rust speed claim. The 87 original necessary HOLD records are preserved; zero human review seconds are not asserted. Recovery uses separate explicit approval for persistence.

**Trade-offs:** wide graph initial planning 7.8262 → 10.5353 ms; first dirty index build 1.0589 → 3.6222 ms; full execution 10.5321 → 11.7598 ms with atomic staging; desktop first optional LOD entry 41.84 → 50.37 ms, mobile-emulated 39.62 → 42.40 ms (deferred fixture cost included). These costs are not hidden. The actual warm selective operations reuse unaffected nodes.

## Reproduce
From a checkout of this source, with Python 3, Node, Rust compiler/native binary as documented and local Chromium/Playwright installed:

```sh
git worktree add --detach ../nol-v31-before efe37be186e6010648e173c7a1cedf0db937c4aa
python -B tools/patec_v32_batch_bench.py --base ../nol-v31-before --rounds 5 --output reports/v32-native/new-run.json
python -B tools/bench_v32_core.py
python -B tools/patec_v32_recovery_bench.py --output recovery-new.json --reps 5
node tests/test_browser_graph_perf_v32.mjs ../nol-v31-before/docs/demo/live_runner.mjs
node tools/bench_geometry_plan.mjs
python -B tests/test_browser_startup_v32.py ../nol-v31-before
```

These timings measure the stated boundaries, not all code or all workloads. Old public tag history remains immutable. Historical legacy gates with missing refs remain HOLD; this is not a production deployment claim.

## Legacy single-record public entry point
Actual N=1 × 5, exact source `1e33bfce31a98bd68a440869ba049e5d7759d852`: Python warm API 80.0029 → 13.8201 ms; Rust warm API 81.0477 → 17.6490 ms; Python cold CLI 215.0750 → 100.1466 ms; Rust cold CLI 300.5920 → 207.5473 ms. Same verified result SHA, unchanged envelope compatibility. [Single-run measurements](single-execution.json), SHA-256 `c6789a133fc46cb011c9754305a78b49e31b8871dec09cfb8b8bf48732c36f2a`.
