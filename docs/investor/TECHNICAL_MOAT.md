# NOL-EATER — Technical Moat & Defensibility

## 1. 4-Language Bit-Identical Deterministic Core
Maintaining byte-identical JSON canonicalization, UTF-8 handling, error quarantine, and SHA-256 reduction across **Python, Node.js, Rust, and C++** simultaneously is non-trivial.
- **Verified Proof**: `72/72` cross-language SHA parity + `5,000` seeded fuzz cases (`seed 120015`) with `0` byte divergences across all four kernels, including malformed UTF-8, CRLF normalization, Windows long paths, and 24 concurrent writes preserving 5 unique records (`verification/v2/phase12.json`).

## 2. Content-Addressed Incremental Execution (99.8% Reuse)
- Mutating 1 root node in a **1,000-node / 10,000-edge** two-layer DAG re-executes only **2 nodes** (root + direct child), reusing **998/1,000 nodes (99.8%)** identically across Python, JS, Rust, and C++ (`verification/v2/phase06.json`).
- Changing a single dependency edge achieves **99.9% reuse**.

## 3. Cryptographic Data-Only Supply Chain (ECDSA P-256)
- Unlike arbitrary plugin ecosystems (`npm`/`pip` scripts that run untrusted code on install), `nol-hub` packs are **declarative data-only manifests** (`join`, `sha`, `check`) signed with **ECDSA P-256 SHA-256 (raw r||s)** against operator-pinned public keys.
- **Verified Proof**: `20/20` adversarial boundary tests rejected (path traversal, hardlinks, corrupt ledgers, orphan references, arbitrary command injection) in `verification/v2/phase09.json`.

## 4. Zero-Dependency Offline Packaging & Strict Static Security
- Single Windows x64 `nol.pyz` + JS bundle with embedded Rust/C++ release binaries — zero runtime network calls.
- All web studio interfaces enforce `Content-Security-Policy: default-src 'none'; script-src 'self'; style-src 'self'` with **0 external CDNs**, passing automated 4-viewport headless Chromium gates.

## 5. Honest Boundaries & Future Moat Work
- **OS-Level Sandboxing**: Currently application-level validation, not a hostile-process OS container/VM sandbox.
- **Multi-OS Binary Packaging (Linux/macOS)**: `[미확인 — Windows x64 verified in v2.0-rc; Linux/macOS release binaries planned for v3.0]`.
- **Network Effect (`nol-hub` public registry)**: `[미확인 — Local/loopback HTTPS verified; public registry launch planned]`.
