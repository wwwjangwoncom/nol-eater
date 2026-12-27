# SPEC-001 — AI Invocation: CLI / MCP Contract
Status: v1.0-rc proposed normative contract; implemented subset based on Ticket 7 (two pinned numeric nodes only).

## Scope and transport
A conforming implementation exposes `node nol.mjs list`, `node nol.mjs inspect <node-id>`, and `node nol.mjs run <node-id> --input <JSON>`. Stdout contains exactly one JSON document plus LF; diagnostic failures also go to stdout (not a fabricated success). Exit 0 denotes an operation completed; exit 1 denotes an application error. Shell-level failures (missing Node, killed process) are transport errors, not a valid result. Run input MUST be an object with exactly `version` and finite numeric `value`. The pinned registry only accepts exact `1.0.0`, even though graph ports may accept caret ranges. `list` provides the pinned registry hash and node descriptors; `inspect` provides ID, name, description, universe, version, ports, contracts, source hash, capabilities.

Stdio MCP uses newline-delimited JSON-RPC 2.0, initialize, notifications/initialized, ping, tools/list and tools/call. The three tools are nol_list, nol_inspect(node_id), nol_run(node_id,input). A successful tool response has structuredContent (same shape as CLI), a text serialization, and isError=false. A known tool execution error has isError=true, a structured error and text. Invalid request/arguments/method/JSON use JSON-RPC errors -32600/-32602/-32601/-32700. Initialize in this implementation echoes requested protocolVersion (default 2025-03-26); interoperability beyond tested stdio methods is not asserted. No ambient network, filesystem write, payment, or model call is granted to a node.

## Determinism and evidence
For a supported node, identical input and pinned source/core yield identical numeric value and result_sha256: SHA-256 of UTF-8 ECMAScript JSON serialization of the numeric result. `duration_ms` is measured and NOT deterministic; backend label is contextual. `extra_llm_calls` MUST be 0 for the tested deterministic execution. Integrity is checked against pinned LF-normalized registry and core hashes; that is distinct from source_sha256 (raw source string). Unknown nodes, wrong versions, malformed JSON, wrong types, extra fields, or nonfinite results MUST fail. No general-purpose arbitrary code invocation, remote MCP, or full MCP spec certification is claimed.

## Examples
```bash
node nol.mjs run demo.double.v1 --input '{"version":"1.0.0","value":7}'
node nol.mjs run demo.add_one.v1 --input '{"version":"1.0.0","value":5}'
```
See schemas/SPEC-001.schema.json, examples/SPEC-001.json, tests/SPEC-001.test.mjs. The schema covers input, descriptor/list, and output payloads; JSON-RPC framing is verified separately by process tests.
