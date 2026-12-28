# X (Twitter) Launch Thread — 10 Posts (Fact-Verified)

**1/10**
AI agents spend 20+ seconds and API tokens rewriting the exact same deterministic scripts every single run.
We built NOL-EATER so AI can click once too: wire locked nodes once, execute locally in milliseconds with 0 runtime LLM calls. 🧵

**2/10**
Measured end-to-end difference:
• Standard repeated AI run: 22.91s
• Locked NOL-EATER graph: 0.40s (5,580% faster)
• 201 real batch jobs: 22.9ms
• Runtime LLM calls: 0

**3/10**
Every reduction is verified bit-identical across 4 independent kernels:
Python · Node.js · Rust · C++
• 72/72 cross-language SHA-256 parity
• 5,000 seeded fuzz cases (seed 120015), 0 byte divergences
• Malformed UTF-8, CRLF, Windows long paths, concurrent writes tested.

**4/10**
Incremental reuse at 1,000 nodes / 10,000 edges:
Mutate 1 root node → only 2 nodes re-run (root + direct child).
998 / 1,000 nodes (99.8%) are reused across all 4 backends.
Change 1 edge → 99.9% reused.

**5/10**
When something breaks, `trace_localize` pinpoints the exact earliest diverging node in topological order and rolls back atomically.
`.nol-v2/graph.json` keeps the last known-good bytes—no silent state corruption.

**6/10**
Transparent benchmarks: we publish all 30 cold/warm CLI samples per language in `bench.json`—including process startup overhead (which is why in-process Python warm p50 is 171ms vs Rust 218ms / C++ 265ms subprocesses). No cherry-picking.

**7/10**
Security boundary:
• `init` indexes files into SHA-256 nodes without executing repo code.
• Data-only packs (`join`, `sha`, `check`) signed with ECDSA P-256 against pinned public keys.
• 20/20 adversarial inputs rejected (path traversal, hardlinks, corrupt ledgers, arbitrary commands).

**8/10**
Drop into Claude, Cursor, or Codex with one read-only MCP stdio block:
`python C:/tools/nol.pyz mcp serve`
Exposes `nol_sha` and `nol_run` with a 256-entry cache and tamper rejection. No write or network side effects over MCP.

**9/10**
Try the entire v3 Studio offline in your browser (strict CSP, 0 external CDNs):
• Live Wire Lab + 100K-node Canvas LOD (0.348ms coarse p95)
• Time-Travel Snapshot Diff
• `nol-hub` 12-node marketplace prototype
• ROI Calculator & raw Benchmarks dashboard

**10/10**
v2.0-rc is verified on Windows x64 (Python 3.13, Node 24, Rust, C++). Linux/macOS prebuilt archives and persistent native workers are next on the v3.0 roadmap.
Explore the docs & repo: https://github.com/wwwjangwoncom/nol-eater
