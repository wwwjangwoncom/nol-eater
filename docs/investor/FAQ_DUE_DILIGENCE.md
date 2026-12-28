# NOL-EATER — Technical & Commercial Due Diligence FAQ

## Q1. Is the "5,580% faster (22.91s vs 0.40s)" claim real or synthetic?
It is a measured end-to-end comparison between standard repeated AI agent generation/execution (22.91s) and executing the locked NOL-EATER graph (0.40s) with 0 runtime LLM calls. Separately, pure kernel CLI benchmarks (including process startup) on a synthetic 1,000-node / 10,000-edge DAG are published with all 30 raw samples per language in `verification/v2/bench.json`.

## Q2. Why is Python faster than Rust/C++ in `bench.json` (171ms vs 218ms / 265ms)?
Look at `method` in `bench.json`: *"CLI wall time with process startup."* The common host is written in Python (`v2/host.py`), so the `python` backend runs in-process, whereas `rust`, `cpp`, and `js` spawn a subprocess per invocation. On pure compute-heavy workloads or persistent worker mode (v3.0 roadmap), native kernels eliminate subprocess startup overhead. We publish the raw numbers transparently rather than hiding startup cost.

## Q3. Does NOL-EATER execute arbitrary untrusted code from repositories?
**No.** `init` indexes regular files into SHA-256 digests without executing repository code, skipping `.git`, `.nol-v2`, `node_modules`, `target`, `__pycache__`, `.env*`, and common key extensions. Signed packs only permit declarative `join`, `sha`, and `check` operations.

## Q4. Is NOL-EATER an OS-level security sandbox?
**No.** As documented in `docs/V2-API.md`, NOL-EATER provides application-level validation and cryptographic integrity (ECDSA P-256 + SHA-256). A local user with privileges to modify host binaries or editor configs is outside the trust model.

## Q5. How does MCP integration work? Is it safe for enterprise agents?
`python nol.pyz mcp serve` exposes read-only `nol_sha` and `nol_run` over stdio with a 256-entry in-memory cache and tamper rejection. It grants **no** filesystem write, remote fetch, or graph commit privileges over MCP. Direct stdio protocol tests pass; individual third-party IDE host integrations remain `[미확인 — separate per-editor check]`.

## Q6. What is the current revenue, customer count, or GitHub traction?
`[미확인 — Pre-launch]`. NOL-EATER v2.0-rc has completed internal 15-phase backend verification, 15-phase frontend verification, and `rc/v2.0-unified` merge rehearsal (0 conflicts). Public launch assets are prepared in `docs/press/` for post-approval release.

## Q7. What platforms are verified today?
- **Verified**: Windows x64, Python 3.13, Node.js 24, Rust stable, MSVC VS 2022 x64 (`nlohmann_json 3.12.0`).
- **Planned (v3.0)**: Linux x64/arm64 and macOS arm64 prebuilt offline archives (`[미확인 — not yet built/tested on Linux/macOS]`).
