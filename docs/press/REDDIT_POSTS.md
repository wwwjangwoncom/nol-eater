# Reddit Launch Drafts (Fact-Based)

## 1. r/LocalLLaMA
**Title**: `Stop burning local tokens on repetitive deterministic steps — NOL-EATER (0 runtime LLM calls, 4-language SHA parity)`

Running local models is great for reasoning, but having an agent re-run a local LLM to perform deterministic file checks, cache digests, or log filtering wastes GPU time and introduces drift.

NOL-EATER compiles those deterministic steps into a content-addressed DAG that runs locally with **0 runtime LLM calls**:
- Single offline Windows x64 `nol.pyz` archive (zero pip/npm install required).
- Identical SHA-256 across Python, Node.js, Rust, and C++ (72/72 parity + 5,000 fuzz tests).
- 99.8% incremental reuse on 1,000-node / 10,000-edge DAGs.
- Read-only MCP stdio server (`nol_sha`, `nol_run`, 256-entry cache).

Raw 30-sample benchmarks (including subprocess startup overhead) are in `verification/v2/bench.json`. Honest caveat: Windows x64 is verified today; Linux/macOS prebuilt binaries are on the v3.0 roadmap.

---

## 2. r/ClaudeCode
**Title**: `Read-only MCP stdio server for deterministic agent graphs (nol_sha / nol_run, 256-entry cache, atomic rollback)`

If you use Claude Code for repeatable repo checks, CI cache digests, or QA gates, you can offload the deterministic parts to NOL-EATER over MCP stdio:
```json
{
  "mcpServers": {
    "nol": {
      "command": "python",
      "args": ["C:/tools/nol.pyz", "mcp", "serve"]
    }
  }
}
```
- **Read-only by design**: MCP exposes only `nol_sha` and `nol_run` with tamper rejection—no filesystem writes or remote fetches over MCP.
- **Fault localization**: `trace_localize` reports the first diverging node and preserves the last valid state on failure.
- **Verified locally**: Direct stdio protocol tests pass; individual third-party IDE host configs are checked separately.

---

## 3. r/OpenaiCodex
**Title**: `One-line Codex MCP registration for deterministic 4-language DAG execution (Python/JS/Rust/C++)`

Register NOL-EATER with Codex CLI in one command:
```bash
codex mcp add nol -- python C:/tools/nol.pyz mcp serve
```
Built and verified alongside Codex v2.0-rc (`7855b18`) with 4-language SHA-256 parity across Python, JS, Rust, and C++ (72/72 checks + 5,000 fuzz cases, 99.8% incremental reuse on 1,000-node DAGs, and ECDSA P-256 signed data-only packs). Interactive browser demo and raw benchmarks are included offline in `docs/`.
