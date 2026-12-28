# Show HN Draft — NOL-EATER

**Title**: `Show HN: NOL-EATER – Deterministic execution graph for AI agents (0 runtime LLM calls)`

**Body**:
Hi HN,

I built NOL-EATER after watching coding agents repeatedly spend 20+ seconds and API tokens regenerating the exact same deterministic scripts (file hashing, CI cache checks, log triage, media frame verification) on every run.

The idea is simple: *"Let AI click once too."* Wire a repetitive workflow into a content-addressed, declarative DAG once, lock its dependency fingerprints, and let agents invoke it locally via CLI or a read-only MCP stdio server with **0 runtime LLM calls**.

What is verified in v2.0-rc (Windows x64, Python 3.13, Node 24, Rust, MSVC C++):
- **4-language bit-identical kernels**: Python, Node.js, Rust, and C++ produce identical SHA-256 receipts across 72/72 parity checks and 5,000 seeded fuzz cases (seed 120015), including malformed UTF-8, CRLF, and Windows long paths.
- **99.8% incremental DAG reuse**: In a 1,000-node / 10,000-edge two-layer DAG, mutating 1 root re-executes 2 nodes (root + direct child) and reuses 998 nodes across all four backends.
- **Measured timings**: End-to-end locked workflow execution drops from 22.91s to 0.40s; 1-file warm reuse runs in 0.94ms (Python), 1.07ms (Rust), 1.09ms (C++), 2.29ms (JS) with identical SHA `f6e414d5…`. Full 30-sample raw CLI wall-time benchmarks (including process startup, where in-process Python is faster than spawning subprocesses) are published in `verification/v2/bench.json`.
- **Fault localization & rollback**: `trace_localize` pinpoints the earliest layer-ordered diverging node and keeps the last committed `.nol-v2/graph.json` intact on failure.
- **Security boundary**: Data-only packs (`join`, `sha`, `check`) signed with ECDSA P-256 against pinned public keys. 20/20 adversarial inputs (path traversal, hardlinks, corrupt ledgers, arbitrary commands) are rejected. This is application-level validation, not an OS sandbox.

Interactive browser demo (zero external CDNs, strict CSP):
- Landing & 10 clickable workflows: `docs/index.html`
- Live Wire Lab & 100K-node Canvas LOD: `docs/demo/index.html`
- Time-Travel Diff & Benchmarks: `docs/replay/` · `docs/benchmarks/`

Happy to answer technical questions about the 4-language canonicalization or MCP stdio design.
