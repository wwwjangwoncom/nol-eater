# NOL-EATER — 1-Page Executive Pitch (Fact-Verified)

> **Tagline**: *"Let AI click once too."* — Deterministic execution graph for AI agents with 0 runtime LLM calls and 4-language bit-identical SHA-256 receipts.

## 1. The Problem
Today's AI coding and ops agents repeatedly invoke LLMs to regenerate, re-parse, and re-verify the exact same deterministic scripts, file checks, CI digests, and triage pipelines. Every repeated run costs latency, API tokens, and introduces non-deterministic drift.

## 2. The Solution: NOL-EATER
NOL-EATER compiles repetitive agent workflows into locked, content-addressed, declarative DAGs. An AI agent wires or invokes a deterministic node graph **once** (via CLI or read-only MCP stdio); every subsequent execution runs locally in milliseconds with **0 runtime LLM calls**, **atomic rollback on first fault**, and **identical SHA-256 receipts across Python, Node.js, Rust, and C++**.

## 3. Verified Technical Proof (v2.0-rc Receipts)
| Metric | Verified Measurement | Evidence Source |
|---|---|---|
| End-to-End Speedup | **22.91s vs 0.40s (5,580% faster)** | v2.0 Frontend & Benchmark Suite |
| Cross-Language Parity | **4 languages (Python / JS / Rust / C++) · 72/72 identical SHA** | `PROGRESS_V2_BACKEND.md`, `v2_verify.py` |
| Fuzz Determinism | **5,000 cases (seed 120015) · 0 byte divergences across 4 kernels** | `verification/v2/phase12.json` |
| Incremental DAG Reuse | **99.8% reuse (998/1,000 nodes)** on 1-root mutation (1K nodes, 10K edges) | `verification/v2/phase06.json` |
| 1-File Warm Reuse | **Python 0.94ms · Rust 1.07ms · C++ 1.09ms · JS 2.29ms** (same SHA `f6e414d5…`) | `verification/v2/before-after.txt` |
| Batch Throughput | **201 real jobs in 22.9ms** · **100K-node Canvas LOD 0.348ms coarse p95** | `docs/index.html`, `docs/demo/` |
| Security Boundary | **ECDSA P-256 signed data-only packs · 20/20 adversarial inputs rejected** | `verification/v2/phase08.json`, `phase09.json` |
| Runtime LLM Calls | **0** during graph execution | All 15 backend & 15 frontend phases |

## 4. Product Surface (v2.0-rc + v3 Studio)
- **Engine**: Offline Windows x64 `nol.pyz` + JS bundle with embedded Python/JS/Rust/C++ kernels, `trace_localize` rollback debugger, and read-only MCP stdio server (`nol_sha`, `nol_run`, 256-entry cache).
- **Studio Web Suite**: Interactive Demo v3 (Live Wire Lab, 100K LOD), Interactive Guide (`docs/guide/`), `nol-hub` Node Marketplace (`docs/hub/`), Time-Travel Replay Diff (`docs/replay/`), Cost/Token ROI Calculator (`docs/roi/`), Benchmarks Dashboard (`docs/benchmarks/`), and 12-Slide Deck (`docs/deck/`).

## 5. Commercial & Market Status (Explicit Non-Claims)
- **Public GitHub Stars / Active Paying Customers / ARR**: `[미확인 — Pre-launch / not yet publicly released]`
- **Enterprise Pricing & GTM Conversion**: `[미확인 — Hypothesis only; ROI calculator uses editable user assumptions]`
- **Third-Party IDE Live Marketplace Distribution**: `[미확인 — MCP stdio verified directly; individual IDE store listings pending]`
