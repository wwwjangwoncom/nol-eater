# NOL V2 backend · Windows x64 release candidate

## Run locally

Use Python 3.13 on Windows x64. The offline archive bundles the kernels, Python crypto modules and T14 commands.
Use Node 24 for the JS backend. The JS bundle supplies its own archive and invokes the Python host.
No npm or pip install is needed to use those artifacts on the tested runtime.

    python nol.pyz init C:\work\example
    python nol.pyz lock C:\work\example
    python nol.pyz run C:\work\example
    python nol.pyz bench C:\work\example

From a source checkout replace python nol.pyz with .\nol.cmd or python nol_v2.py.
The directory argument is the trust boundary. Only select a local checkout you approve.
A single init command indexes regular files, including untracked files, as content-digest nodes.
It skips .git, .nol-v2, node_modules, target, __pycache__, .env* and common key extensions.
The project does not execute code found in the imported repository.
After a file changes repeat init and lock. The run command verifies the snapshot first.
Bench reports cold and warm run times in ns after verification. Timings are not part of a deterministic digest.

## Data contract

Send a single UTF-8 JSON object over stdin. Results use compact JSON followed by LF.
Use unique keys, strings, booleans and safe integers. No NaN or Infinity.
On invalid input the host exits 2. Graph failures identify first_fault and leave the last committed output intact.
Set NOL_BACKEND to python (default), js, rust or cpp. All four use the same host for files, orchestration and transport.
The independent kernels implement the deterministic reductions. With no arguments the JS bundle reads kernel NDJSON.
Kernel records carry ok and value or error. A successful batch process may include individual rejected records.
Do not treat a process exit code alone as proof that its application results succeeded.

## Graph API

    python nol.pyz graph run 4 < graph.json

Example graph.json

    {"nodes":[{"id":"a","op":"join","value":"hello","deps":[]},{"id":"b","op":"sha","value":"","deps":["a"]}]}

The optional worker count is 1–16. Nodes in each sorted topological layer run in independent worker batches.
Python uses threads. No CPU speedup is guaranteed. Input order in deps is significant.
join concatenates value with parent results. sha hashes that UTF-8 string. check requires one parent equal
to value, returning their concatenation. fail triggers rollback. Optional expected maps IDs to known-good outputs.
trace_localize takes {"steps":[{"id":"a","ok":true,"expected":"a","actual":"b"}]} and returns the first differing ID.
Order is by layer then ID for graph execution. This identifies the earliest observed discrepancy, not a causal proof.
State and dependency fingerprints live under .nol-v2/graph.json for the last graph in a project.
Use separate directories for independent workflows. No external changes are rolled back.

## MCP stdio

The common server command is python C:/tools/nol.pyz mcp serve. Use this single server definition for JSON hosts.

    {"mcpServers":{"nol":{"command":"python","args":["C:/tools/nol.pyz","mcp","serve"]}}}

For Codex CLI the equivalent registration is codex mcp add nol -- python C:/tools/nol.pyz mcp serve.
The server exposes nol_sha with text and optional expected SHA-256.
Use nol_run with node_id, input and optional expected to invoke one of the advertised offline operations.
The output digest for nol_run covers the canonical result value without a trailing LF. Kernel CLI receipts hash the entire output line including LF. Its in-memory cache holds 256 entries.
MCP is read-only and does not grant filesystem, remote fetch or graph commit privileges. The protocol was tested directly over stdio.
Application-specific configuration and connection are separate checks.

## Capture and gates

Use scan-handoffs, record --stdin, status or export-graph from the project root.
The input directory is handoffs and the ledger is .nol-v2/capture.json. See T14-auto-capture.md for record fields.
The V2 host rejects dangling parent references before committing a proposed ledger.

    python nol.pyz gate community.engage_checklist.v1 < engagement.json

- prompt.codex_4lang_pack.v1 takes strings base, branch and db plus string arrays protected and contracts.
- demo.visual_gate.v1 takes viewports.desktop and viewports.mobile with integer label_overlaps, clipping_count, console_errors, external_requests and missing_cta. Each must be zero.
- community.engage_checklist.v1 takes liked, replied and followed. Only followed may be "not_available".
- deploy.pages_safe.v1 takes allowed_paths with trailing slashes, changed_files, visual_pass, live_url, expected_marker, status and body.
  An optional --fetch after the node ID performs a GET only for the configured project Pages host.
  It never pushes or deploys. Without --fetch the caller supplies HTTP evidence. Supply the preceding visual gate result.

## Data-only signed packs

Use a dedicated project folder. Generate a P-256 PEM private key outside that folder. Supply private key bytes only to sign over stdin.
Pin the public key independently of downloaded content. The manifest contains name and nodes with only sha, join or check.

    python nol.pyz sign manifest.json < private.pem > signed.json
    python nol.pyz install signed.json PUBLIC_HEX
    python nol.pyz connect demo DIGEST PUBLIC_HEX
    python nol.pyz execute demo PUBLIC_HEX
    python nol.pyz disconnect demo

Signatures use ECDSA P-256 SHA-256, raw r||s, and an uncompressed public point. The digest is SHA-256 of the canonical manifest without LF.
For HTTPS install, set NOL_PACK_HOST to the trusted exact host[:port] and replace signed.json with its HTTPS URL.
Redirects are blocked. Disconnect removes the active mapping and leaves the content-addressed data installed.
Use a shell with byte-preserving redirection such as cmd.exe. Do not store signing keys in a checkout.
The guard command accepts paths and kind on stdin. The boundary excludes arbitrary commands in graphs and packs.
This is application-level validation, not a hostile-process OS sandbox. A local user who can change the host, editor configuration,
trusted binaries or project contents is outside the trust model. State checksums detect corruption, not malicious re-signing.

## Verification and examples

Run python examples/v2_examples.py for five examples using disposable files, a loopback server and FFmpeg.
The video example requires FFmpeg or imageio-ffmpeg. The graph processes digests and values. Only the trusted example driver starts processes.
Use python tests/v2_verify.py 13 for final parity after building the kernels. Phase 11 reruns the benchmark.
See verification/v2/bench.json for raw samples, summary statistics and methodology. A cache hit does not imply a faster end-to-end run.
The workload is synthetic, two layers of 500 nodes with 20 inputs per sink.

Build on Windows with VS 2022 x64, Rust stable, Node 24 and Python 3.13.
Install nlohmann_json 3.12.0 under .git/headers, install cryptography, cffi and typing_extensions, and prefetch Cargo dependencies.
Run v2/build.cmd and v2/build_legacy.cmd, then python v2/package.py. Release archives are written to .git/offline.
Use git -c core.autocrlf=false clone -b feat/v2-mega-engine FILE.bundle workspace to preserve byte pins.
