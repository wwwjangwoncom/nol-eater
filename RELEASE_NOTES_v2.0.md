# NOL-EATER v2.0 Release Notes

> **Status**: Verified Release Candidate (`rc/v2.0-unified` @ `63a395e`, merging `feat/v2-mega-engine` @ `468f69d` + `feat/v2-mega-frontend` @ `8b6b562`, plus v3 Studio suite on `feat/v3-overnight-studio`). Local-only until operator publication approval.

## Highlights

### 1. 4-Language Deterministic Execution Engine (`feat/v2-mega-engine`)
- **Bit-Identical Kernels**: Python 3.13, Node.js 24, Rust stable, and C++ (MSVC x64 / `nlohmann_json 3.12.0`) produce identical SHA-256 receipts across **72/72 parity checks** and **5,000 seeded fuzz cases (seed `120015`)** with `0` byte divergences (including malformed UTF-8, CRLF, Windows long paths, and 24 concurrent writes preserving 5 unique records).
- **99.8% Incremental DAG Reuse**: On a 1,000-node / 10,000-edge two-layer DAG, mutating 1 root node re-executes only 2 nodes (root + direct child), reusing 998/1,000 nodes across all four backends (99.9% reuse on 1-edge edit).
- **Fault Pinpoint & Atomic Rollback**: `trace_localize` identifies the earliest layer-ordered discrepancy and preserves `.nol-v2/graph.json` intact on failure.
- **Read-Only MCP Stdio Server**: Exposes `nol_sha` and `nol_run` with a 256-entry cache and tamper rejection — zero filesystem write or remote fetch privileges over MCP.
- **ECDSA P-256 Signed Data-Only Packs**: Declarative `join` / `sha` / `check` manifests verified against pinned public keys; 20/20 adversarial inputs (path traversal, hardlinks, corrupt ledgers, orphan refs, arbitrary commands) rejected.
- **Offline Packaging**: Windows x64 `nol.pyz` + JS bundle with embedded Rust/C++ binaries and zero runtime pip/npm installs.

### 2. Interactive Studio & Verification Suite (`feat/v2-mega-frontend` + `feat/v3-overnight-studio`)
- **Landing & 10-Workflow Gallery (`docs/index.html`)**: 10 clickable real-world deterministic pipelines with live Input/Output JSON, 64-hex SHA-256 receipt, and node chain preview + 4-Step Spotlight Onboarding Tour & 3-Minute Challenge.
- **Interactive Demo v3 (`docs/demo/`)**: Live Wire Lab, `trace_localize` crimson debugger, Before vs After simulator, 100K-node Canvas LOD (0.348ms coarse p95), and `Ctrl+K` command palette.
- **Interactive Technical Guide (`docs/guide/`)**: Live search + 1-click Copy across Quickstart, CLI Reference, MCP Stdio, 4-Language Architecture, and Security Model.
- **`nol-hub` Marketplace Prototype (`docs/hub/`)**: 12 signed deterministic nodes with category filter, SHA badges, and 1-click "Connect to Graph" SHA chaining.
- **Time-Travel Replay (`docs/replay/`)**: 6-step snapshot timeline slider + red/green diverging node SVG diff.
- **Cost/Token ROI Calculator (`docs/roi/`)**: Real-time savings & break-even SVG chart with `99.8%` preset.
- **Benchmarks Dashboard (`docs/benchmarks/`)**: Live p50/p95/p99 boxplots rendered directly from raw 30-sample `verification/v2/bench.json`.
- **12-Slide Presentation Deck (`docs/deck/`)**, **Investor Dataroom (`docs/investor/`)**, **Press/Launch Kit (`docs/press/`)**, **60s 1080p Launch Film**, **30s 1080×1920 Shorts**, **15s GIF**, and **12-Asset Brand Pack**.

## Verified Quality Gates
- **EN/KR i18n**: 8/8 bilingual pages verified (0 overflow, 0 broken glyphs).
- **Accessibility & Security**: 10/10 pages strict CSP (`default-src 'none'`), 0 external CDNs, 0 inline scripts, v3 JS bundle `89.7 KB`.
- **4-Viewport QA**: 40/40 real Chromium screenshots (`390x844`, `768x1024`, `1440x900`, `1920x1080`) with 0 collisions and 0 console errors.
- **Internal Link Integrity**: 0 broken internal links (`docs/V3_SITE_INTEGRITY_MANIFEST.json`).

## Known Limitations (Transparent Scope)
- Verified target platform is **Windows x64** (`Python 3.13`, `Node 24`, `Rust`, `MSVC 2022`). Linux/macOS offline archives are planned for v3.0.
- Application-level validation boundary (not a hostile-process OS VM sandbox).
- Third-party IDE MCP host UI connections and public GitHub Pages deployment remain separate post-release checks.
