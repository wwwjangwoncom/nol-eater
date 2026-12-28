# NOL-EATER — Competitor & Category Matrix

> Scope: Technical comparison based strictly on publicly documented architecture categories and NOL-EATER v2.0-rc verified receipts. Where competitor internals or pricing are not independently benchmarked on this machine, the table identifies gaps in measurement.

| Capability | NOL-EATER (v2.0-rc) | General Agent Frameworks (e.g., LangGraph / CrewAI) | Workflow Orchestrators (e.g., Temporal / Airflow / n8n) | Build Systems (e.g., Bazel / Nix) |
|---|---|---|---|---|
| **Runtime LLM Calls on Repeat Execution** | **0** (verified) | Typically ≥1 per step unless custom-coded | 0 (code-defined) | 0 |
| **4-Language Bit-Identical Kernel Parity** | **Yes** (Python, JS, Rust, C++ · 72/72 SHA + 5,000 fuzz) | No (single-language SDK) | No | Content-addressed, but build-focused |
| **Incremental DAG Reuse (1K-node)** | **99.8% verified** (998/1,000 reused on 1-root edit) | No comparable run recorded | Partial / manual caching | High (build targets) |
| **First-Fault Pinpoint + Atomic Rollback** | **Built-in** (`trace_localize` + state preservation) | Varies by checkpointing | Retries / sagas (manual) | Build fail-fast |
| **Data-Only Signed Packs (ECDSA P-256)** | **Verified** (raw r\|\|s, pinned pubkey, no arbitrary code) | No | Plugin code execution | Store signatures (Nix) |
| **Native Read-Only MCP Stdio Server** | **Verified** (`nol_sha`, `nol_run`, 256-entry cache) | External adapters | External plugins | No |
| **Zero-Install Offline Single Archive** | **Verified** (`nol.pyz` on Win x64 Python 3.13) | Requires pip/npm & cloud keys | Requires server/DB cluster | Heavy toolchain |
| **Production Adoption / Ecosystem Size** | `[미확인 — Pre-launch]` | Large developer ecosystem | Mature enterprise adoption | Mature enterprise adoption |

## Key Positioning Takeaway
NOL-EATER does **not** compete with LLMs on creative reasoning; it acts as the **deterministic execution substrate underneath AI agents** — turning any verified agent procedure into a zero-token, millisecond, cryptographically auditable graph.
