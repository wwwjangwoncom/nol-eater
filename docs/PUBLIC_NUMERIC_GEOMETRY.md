# Public native numeric geometry profile

Independently authored MIT-licensed Rust implementation of the **public**
length-prefixed geometry wire protocol (baseline c0539dbf803005da9cce8789d57559150e3b99a4).
Only public interface and arithmetic instructions were used. The private restored
full geometry implementation is not included; no claim of full parity.

Build from repository root (installed Rust compiler required; no download):
```
python -B build_geometry_native.py
node src/tests/test_branch_impact.mjs
node tests/test_public_numeric_geometry.mjs
```

Rust executes only pure finite-number linear chains (1–128 nodes, one final answer,
LOAD input, finite numeric CONST, arithmetic + - * / %, unary -, RETURN).
Malformed frames, graph-ID conflicts, missing RETURN, nonfinite results, excessive
resource requirements and state/trace/cache operations are rejected by the daemon.
The JS reference handles other graph shapes and types, unsupported ops, custom hosts,
or unavailable binary. No claim that all programs run in Rust. Every node result
is returned in graph order; independent IDs remain intact.

The source is `src/engine/nol_geo_numeric.rs`. Build creates a local executable;
no binary distributed in source commits. Runtime LLM calls: 0. Existing public branch
impact test exercises 48 actual native branch executions; additional tests check 100
arithmetic chain pairs, custom host, exact edge identity and malformed frames.

`node tools/bench_geometry_plan.mjs` compares synthetic wide-DAG resolver only
against fixed public ancestor; not whole-runtime performance.
