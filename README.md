# NOL-EATER

**Let AI click once too.** Build once, verify once, reuse.

### Why not just Python or n8n? Try the failure-recovery proof.

With Python 3 and the declared V3 dependencies installed, clone the **V3.3 candidate** and run the local fault-injection harness (no account/API key needed):

```bash
python -B tools/v33_io_probe.py
```

Verified Windows fixture: **8/8 isolation checks, 7 corrected-original recoveries, one deliberate UNKNOWN/HOLD (one effect only), 0 silent corruption observed**. The deterministic result SHA is `e53c1de08b09fd96eb3ab0ce8bd383698ae5edae60b0a9077c568cdfd8f35980`. In the 10K-node exact-ID lookup (100 queries x 10 rounds), median indexed lookup was 0.05595 ms vs linear 21.01995 ms; full proof wall time 1.030 s with dependencies installed. [Local JSON evidence](reports/v33-io.json).

The probe uses synthetic local HTTP and file I/O, not production data or remote APIs. It reports explicit PASS/HOLD/FAIL evidence; timing and successful recovery depend on the environment. See [reproduction instructions](REPRODUCE.md). First-time dependency installation is not included in a 10-second experience claim.

| Approach | Repeatable execution / failure evidence |
|---|---|
| General LLM agent | Flexible judgment; repeated inference and output need independent validation. |
| Plain Python | Can be fast and deterministic; contracts, pins, audit and recovery must be implemented explicitly. |
| [n8n](https://docs.n8n.io/flow-logic/error-handling/) | Visual orchestration and error workflows; reproducible contract/hash proof needs workflow-specific configuration. |
| NOL-EATER | Versioned node identity, explicit contracts, SHA receipts and selective replay; actual behavior tested per fixture. |

This is a capability comparison, **not a measured speed/cost comparison against n8n or every LLM**.


### V3.2 release candidate — measured, not promised

| Same-boundary synthetic workload | Before p50 | After p50 |
|---|---:|---:|
| Deep DAG plan + init (5K nodes × 5) | 1,184.22 ms | **7.46 ms** |
| Warm leaf-only edit (10K nodes × 25) | 1.04 ms | **0.0065 ms** |
| Native verified batch (1K records × 5) | 517.13 ms | **29.95 ms** |

Verified Python batch is still slightly faster on this fixture (**26.73 ms**). [Raw measurements, methods and trade-offs](docs/benchmarks/v32/README.md). These are fixed-denominator local serial measurements, not universal speedups.

**Try one node after cloning this candidate (Python 3; no login or API key):**

```bash
python -B nol.py run demo.add_one.v1 --input '{"version":"1.0.0","value":41}'
```

Expected: `42`, `extra_llm_calls: 0`, result SHA-256 `73475cb40a568e8da8a045ced110137e159f890ac4da883b6b17dc651b3a8049`.

[15-second demo GIF](docs/social/nol-eater-v3-teaser-15s.gif) · [60-second 1080p video](docs/social/nol-eater-v3-launch-60s-1080p.mp4) · [Live browser demo](https://wwwjangwoncom.github.io/nol-eater/demo/) (published version may differ from this candidate).

From Algebra to Geometry. One node, one role. Connect to install; disconnect to uninstall.

[![Release v2.0](https://img.shields.io/badge/release-v2.0--rc-0ea5e9)](#benchmarks--evidence)
[![License: MIT](https://img.shields.io/badge/license-MIT-22c55e)](LICENSE)
[![4 Languages 72/72](https://img.shields.io/badge/4_languages-72%2F72_identical_SHA-f59e0b)](#4-language-parity)
[![0 Runtime LLM](https://img.shields.io/badge/runtime_LLM-0_calls-82f5e8)](#30-second-quickstart)

![NOL-EATER 15-second demo](docs/social/nol-eater-v3-teaser-15s.gif)

Run the local graph repair demo without sign-in: `python -m http.server 8000 --directory docs --bind 127.0.0.1`, then open `http://127.0.0.1:8000/demo/`. This branch is a release candidate; historical audit proof remains HOLD when required private refs are unavailable.

---

## 30-Second Quickstart

Clone and execute a deterministic node with **0 runtime LLM calls** in Python or Node.js:

```bash
git clone https://github.com/wwwjangwoncom/nol-eater.git && cd nol-eater && python nol.py list
python nol.py run demo.add_one.v1 --input '{"version":"1.0.0","value":41}'
node nol.mjs run demo.add_one.v1 --input '{"version":"1.0.0","value":41}'
```

Expected output (verified identical `result_sha256` across Python and Node.js in a fresh directory, exit code `0`):

```json
{"node_id":"demo.add_one.v1","result":{"type":"number","value":42},"result_sha256":"73475cb40a568e8da8a045ced110137e159f890ac4da883b6b17dc651b3a8049","extra_llm_calls":0}
```

List registered nodes (`registry_sha256: 112e52ef5c3460e43a02f9cc2f2f3009973c15fcf4a1f00a91d5892c6b674c87`):

```bash
python nol.py list
```

---

## Verified Numbers

| Metric | Measured Result | Scope |
|---|---|---|
| **End-to-End Speedup** | **22.91 s → 0.40 s (one historical fixture)** | [One briefing fixture](docs/benchmarks/t12-ab/README.md), 3 runs per side, 0 runtime LLM calls |
| **4-Language Parity** | **72 / 72 identical SHA-256** | Python, Node.js, Rust, C++ (+ 5,000 fuzz cases, seed `120015`) |
| **Batch Throughput** | **201 real jobs in 22.9 ms** | 135 nodes, 38 constellations, 100K-node Canvas LOD `0.348 ms` p95 |

---

## 1-Block MCP Server Setup

Connect NOL-EATER to Claude Desktop, Cursor, or Codex CLI as a read-only MCP stdio server:

```json
{
  "mcpServers": {
    "nol-eater": {
      "command": "node",
      "args": ["nol-mcp.mjs"]
    }
  }
}
```

Or with the v2.0-rc offline Python archive (`nol.pyz`):

```bash
codex mcp add nol -- python C:/tools/nol.pyz mcp serve
```

---

## Explore Interactive Studio (Zero External CDNs)

- **Landing & 10 Clickable Workflows**: [docs/index.html](docs/index.html)
- **Interactive Demo v3 (Live Wire Lab & 100K LOD)**: [docs/demo/index.html](docs/demo/index.html)
- **Interactive Guide & CLI Reference**: [docs/guide/index.html](docs/guide/index.html)
- **nol-hub Node Marketplace (12 Signed Nodes)**: [docs/hub/index.html](docs/hub/index.html)
- **Time-Travel Snapshot Diff (`trace_localize`)**: [docs/replay/index.html](docs/replay/index.html)
- **Cost / Token ROI Calculator**: [docs/roi/index.html](docs/roi/index.html)
- **4-Language Benchmarks Dashboard**: [docs/benchmarks/index.html](docs/benchmarks/index.html)
- **12-Slide Presentation Deck**: [docs/deck/index.html](docs/deck/index.html)

---

## GitHub Metadata & Star CTA

> **About**: `Build once, verify once, reuse deterministic nodes.`
>
> **Topics (14)**: `ai-agents`, `ai-tools`, `deterministic`, `workflow-automation`, `node-editor`, `mcp`, `mcp-server`, `cli`, `python`, `rust`, `cpp`, `javascript`, `llm`, `developer-tools`

If NOL-EATER saved your agent loop tokens or debugging time, **[Star the repository on GitHub](https://github.com/wwwjangwoncom/nol-eater)**.

---

<details>
<summary><strong>Benchmarks &amp; Evidence (30-Pair Raw JSON + Incremental Reuse)</strong></summary>

### 4-Language Parity &amp; 1-File Warm Reuse (`verification/v2/before-after.txt`)

| Runtime | Cold (ms) | Warm Reuse (ms) | SHA-256 Receipt |
|---|---:|---:|---|
| Python 3.13 | 4.73 | **0.94** | `f6e414d54b2a074b…` |
| Rust (release) | 16.88 | **1.07** | `f6e414d54b2a074b…` |
| C++ (MSVC x64) | 19.30 | **1.09** | `f6e414d54b2a074b…` |
| Node.js 24 | 81.02 | **2.29** | `f6e414d54b2a074b…` |

### 1,000-Node / 10,000-Edge Two-Layer DAG (`docs/benchmarks/bench_v2_rc.json`, 30 pairs, CLI wall time incl. process startup)

| Runtime | Warm p50 (ms) | Warm p95 (ms) | Cold p50 (ms) | Incremental Reuse (1-Root Edit) |
|---|---:|---:|---:|---:|
| Python 3.13 | 171.4 | 227.3 | 174.8 | **99.8%** (998 / 1,000) |
| Rust | 217.9 | 300.3 | 272.6 | **99.8%** (998 / 1,000) |
| C++ | 265.2 | 400.8 | 335.4 | **99.8%** (998 / 1,000) |
| Node.js 24 | 403.5 | 583.1 | 610.3 | **99.8%** (998 / 1,000) |

*Note on CLI startup*: The common host runs in Python (`v2/host.py`), so in-process Python avoids per-invocation subprocess startup paid by Rust/C++/Node.js in single-shot CLI mode. All 30 raw samples per language are published in [docs/benchmarks/bench_v2_rc.json](docs/benchmarks/bench_v2_rc.json).

### Fault Pinpoint &amp; Security Proofs
- `trace_localize`: identifies the earliest topological layer discrepancy and rolls back `.nol-v2/graph.json` atomically.
- Signed Packs: declarative data-only manifests (`join`, `sha`, `check`) verified with ECDSA P-256 SHA-256 against pinned public keys.
- Boundary Guard: 20 / 20 adversarial inputs rejected (path traversal, hardlinks, corrupt ledgers, orphan refs, arbitrary commands).

</details>

<details>
<summary><strong>Honest Limits &amp; What This Is NOT</strong></summary>

- **What this is NOT**: NOL-EATER is an application-level deterministic execution graph, **not** an LLM reasoning engine and **not** a hostile-process OS/VM security sandbox.
- **Verified OS**: Windows x64 (`Python 3.13`, `Node 24`, `Rust stable`, `MSVC 2022`). Linux/macOS prebuilt offline archives are planned for v3.0 (see [v3.0_ROADMAP.md](v3.0_ROADMAP.md)).
- **MCP Scope**: Direct stdio protocol (`initialize`, `tools/list`, `tools/call`, cache hit, tamper rejection) is verified; individual third-party IDE host configurations are checked separately.
- **Security Boundary**: A local user with privileges to modify host binaries or editor configurations is outside the trust model.

</details>

## License

[MIT](LICENSE)
