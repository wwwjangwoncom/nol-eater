# NOL-EATER — 3-Minute Live Investor Demo Script

> **Total Duration**: 180 seconds · **Environment**: Local static server (`docs/`) + local `nol_v2.py` (100% offline, 0 external CDNs, 0 live API flake risk).

## 0:00 – 0:30 · Hook & Problem (`docs/index.html`)
- **Action**: Open Landing Page (`docs/index.html`). Point to the hero headline *"Let AI click once too."* and the verified metric card: **22.91s vs 0.40s (5,580% faster)** · **4 languages 72/72 identical SHA** · **runtime LLM 0**.
- **Voiceover**: "AI agents waste massive latency and API budget rewriting the same deterministic scripts every single run. NOL-EATER lets an agent wire a locked graph once and reuse it in milliseconds with zero runtime LLM calls."

## 0:30 – 1:15 · Live Wire Lab & Bug Localization (`docs/demo/index.html?mode=wire`)
- **Action**: Click **Launch Interactive Demo v3 → Live Wire Lab**. Run the chain to show real-time millisecond execution and 64-hex SHA-256 receipt. Then click **Inject Bug (`trace_localize`)**.
- **Voiceover**: "Watch what happens when an upstream node drifts: `trace_localize` highlights the exact first diverging node in crimson and rolls back atomically so corrupted state is never committed."

## 1:15 – 1:50 · Time-Travel Replay & 100K-Node Scale (`docs/replay/` → `docs/demo/?mode=lod100k`)
- **Action**: Scrub the Time-Travel Replay slider (`docs/replay/`) from `t=1` to `t=6` comparing Baseline vs Mutated AST Branch, then switch to **100K LOD** (`docs/demo/index.html?mode=lod100k`) and zoom smoothly.
- **Voiceover**: "Every snapshot is diffable node-by-node. And at scale, our Canvas LOD engine renders 100,000 nodes across 38 constellations at 0.348ms coarse p95."

## 1:50 – 2:30 · Real Benchmarks & ROI (`docs/benchmarks/` → `docs/roi/`)
- **Action**: Show `docs/benchmarks/` (raw 30-pair cold/warm boxplots for Python, Rust, C++, JS from `bench.json`, plus 99.8% incremental reuse). Then open `docs/roi/` and click the `99.8%` preset.
- **Voiceover**: "These aren't synthetic marketing charts — they're rendered directly from our 30-pair v2.0-rc benchmark JSON. On a 1,000-node DAG, mutating one root reuses 998 nodes (99.8%)."

## 2:30 – 3:00 · Ecosystem & Close (`docs/hub/` → `docs/guide/`)
- **Action**: Open `nol-hub` (`docs/hub/`), click `+ Connect to Graph` on a signed P-256 node, show the live 64-hex chained SHA-256 receipt, and close on the 1-block MCP stdio config in `docs/guide/`.
- **Voiceover**: "Any team can drop NOL-EATER into Claude, Cursor, or Codex via one MCP stdio block — zero cloud lock-in, zero runtime tokens, cryptographic determinism."
