# NOL-EATER v1.0-rc
Run without installing dependencies: `python3 ./nol.py list`.
Windows full candidate: 57/57, 10,000 fuzz cases with zero diffs, 100-node Rust 13.4x. SPEC 72/72; JS/Py/Rust/C++ SHA match (44 inputs). Claude MCP 2.053 ms; Pickle Linux 0.002 ms (reported), same result 14.

**Think once. Reuse deterministically. Catch silent bugs before they ship.**

[Public challenge](LEADERBOARD.md) · Permanent credits open for the first verified entry.

## CLI / MCP isolated preview — not a release

This RC incorporates a source-only reconstruction from the verified Ticket 7 backup (local candidate commit `1e31ca70e55ee72a4092b5726053045f298a367d`). The historic private candidate commit is not in the public ancestry; this RC merges the reviewed source-only reconstruction, not the private release tree. It preserves the public main baseline and the locked grader, and does not modify the original Windows 03b protected files. No Windows binaries, private workspaces, logs, credentials, or private project data were added. Only the pinned JavaScript core, CLI/MCP files, version contract and English/Korean UI source are included; the standalone native GUI/server is not packaged in this preview.

### Python-only Linux preview (no Node, no pip dependencies)

Clone the public release candidate and run:

```sh
git clone -b v1.0-rc https://github.com/wwwjangwoncom/nol-eater.git && cd nol-eater
python3 ./nol.py list
python3 ./nol.py run demo.double.v1 --input '{"version":"1.0.0","value":7}'
```

Optional: `python3 ./nol.py inspect demo.double.v1`. Python reads the SHA-pinned registry and interprets its restricted ingress/arithmetic source, rather than returning stored answers. It supports only the two pinned demo contracts (finite binary64 numeric input); it rejects unknown nodes, bad versions, extra fields, corrupt registry/core and unsupported source. It is **not** the full NOL geometry engine, JavaScript interpreter, MCP server, sandbox or GUI. Backend is reported honestly as `python-pinned`. The result hash is identical to the original Node geometry result for the example (14): `8527a891e224136950ff32ca212b45bc93f69fbb801c3b1ebedac52775f99e61`. Duration and backend differ. Independent comparison: 318 matching finite outcomes, 2 matching overflow rejections, 3 list/inspect comparisons, 11 negative tests, 3 integrity tests and one isolated Python run with empty PATH and site packages disabled. The verification script uses Node only as the independent development oracle; ordinary Python CLI operation needs Python alone. No additional LLM calls. Pickle reported running the Python CLI in its Linux environment without Node: result 14, identical SHA-256, 0.002 ms, zero extra runtime LLM calls.

### Run on Linux (Node.js 24)

```sh
git clone -b v1.0-rc https://github.com/wwwjangwoncom/nol-eater.git && cd nol-eater
node ./nol.mjs list
node ./nol.mjs run demo.double.v1 --input '{"version":"1.0.0","value":7}'
```

Expect two pinned demo nodes and JSON result value 14, `result_sha256` = `8527a891e224136950ff32ca212b45bc93f69fbb801c3b1ebedac52775f99e61`, backend geometry, extra_llm_calls 0. Duration varies. For MCP use `node ./nol-mcp.mjs` (local stdio JSON-RPC; nol_list, nol_inspect, nol_run). CLI/MCP tests: `node src/tests/test_ticket07_cli_mcp.mjs`. Both demos use the exact version 1.0.0 and finite numeric input, not arbitrary source execution. No API key or subscription is needed for these examples. The core and registry are pinned. Do not treat this as a general sandbox.

### Verification and known limitations

- Full private Windows candidate (separate from this public source-only RC): original 57-case regression suite passed 57/57 in isolated normal mode after the Windows compiler PATH fix. Safe-mode baseline was 51/57 because six normal-mode tests are intentionally blocked. EN/KO static audit remained 128/129; full Linux GUI/native product verification and release packaging are separate gates.
- This reconstructed Linux source preview: list, run, and existing CLI/MCP integration test verified with Node 24; Python preview independently checked against the Node engine, including errors, integrity checks and repeated result hashes. Full Linux GUI/native/self-host/release verification remains **unverified**. No general cross-platform deployment or Linux GUI claim.
- Locked grader SHA-256: `16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208`. Original Windows 03b 80/80 and private master unchanged. This public RC integrates the three preview branches and the tested PATH fix; the full private regression result is not claimed as a fresh public RC suite.

## Honest Limits

- The replay worker tests trusted in-memory JS graphs and generated media. POST /api/bundle/verify provides no general sandbox or arbitrary-code safety guarantee. External state, imports and real I/O are outside this test.
- Seven showcase examples measure replay latency only. Neither the entire IDE nor AI bills inherit these ratios. Shortest JS used fewer tokens in part of an earlier single-task comparison. No paid AI billing, native OS picker, completed download or live Bevy game was verified.
- Trace collection and filtering are linear. Localization assumes one persistent, non-cancelling deficit in a linear chain and a later correction can hide it. A candidate is reported `verified` only when an isolated faulty replay, a single-slot ablation, and two baseline replays restore the full semantic trace and final result; two-slot deficits, compensating changes, no fault, truncated traces and non-reproducible replays return `inconclusive` with a null id. That is evidence for this deterministic fixture, not universal causal proof. Post-localization verification — thanks to Mahmoud Angelović on Dev.to.
- Run 8 historical coverage has 634 raw entries and 571 unique entries. A_native (native_nol) has 7 raw. A_foreign_js (sandbox_foreign_js) has 169 raw and 154 unique. The generic Rust path still has 392 unsupported cases. These counts are separate from the seven showcase examples.
- The runner checks the grader hash and prior evidence file. It does not rerun the grader or the full 56-test suite. The native isolation test runs only with the matching local binary.

## 30-second start

This repository holds the 03b source and evidence tree (`src/`, `NOL_TASK/`, `projects/`) together with the launch kit. Run from the repository root with Node 24. No account or API key is needed.

```sh
node bench.mjs
```

Read [the receipt](RESULTS.md) and [raw samples](results.json). A failed assertion stops the run. Use only the output of a successful run. The original handoff commit alone lacks untracked inputs.

![30-second replay of the included results](demo.gif)

For interactive playback run `python -m http.server 8080 --bind 127.0.0.1 --directory .` from the repository root. Open http://127.0.0.1:8080/demo-split/ and press Play. The GIF is a fixed rendering of the included receipt. The HTML reloads your results. Playback stretches the recorded phases for readability.

## What changed?

1. Change a shared chart color. NOL_TASK/impact_benchmark.mjs exercises the same verification worker as the endpoint, without HTTP or UI overhead. Two warm workers alternate order and roles across 12 edits. Four of seven examples run. All seven output fingerprints must match full replay. Restoring the original reuses all seven within the session. Zero additional model calls. The two cold samples are separate.
2. Shorten each of 25 slots from 16 ticks to 12 in memory. The old project returns 100% buildings cleared at tick 300 of 400. The current aggregation checks progress. The coverage test accepts 300 and rejects 301 and 400. Separately, geo_native.mjs uses a WeakMap per universe to prevent plan collisions. Windows branch testing checks 12 universes across four rounds.
3. NOL_TASK/trace_localize.mjs injects one missing tick at each position in turn. Only recorded cursors guide diagnosis. After bounded bisection (at most 5 probes), the candidate must pass an isolated replay check: the faulty run is reproduced on a cloned snapshot, only that slot is restored, and the full semantic trace and final result must match the baseline twice. Otherwise it returns `inconclusive` with a null id instead of naming a slot. The harness checks the answer against the injected position, undoes each edit, checks addresses and compares final output: 25/25 single-deficit cases verified, 6/6 compound, compensating or incomplete traces expected `inconclusive`.

The historical WebView2 sample used DataTransfer in a temporary copy. It is a single UI observation. The hypothetical USD example uses a made-up rate for arithmetic only. Local compute and electricity are unpriced.

## The game behind the bug: Mammoth Strike

**Mammoth Strike** is a 3D city-smashing game heading to Steam. NOL-EATER grew out of building it across Antigravity, Codex, GPT, and Gemini. You are a woolly mammoth that grows past 27 m, leads up to five calves, and brings down Tokyo one building at a time. *EXTINCTION WAS A SAFETY MEASURE.*

The 400-tick battle simulation in this repository is that game's constellation edition: [`projects/mammoth_strike_constellation.nolproj`](projects/mammoth_strike_constellation.nolproj) keeps its state in 25 tick slots of 16 ticks each. Shorten the slots and the old run still reports 100% of buildings cleared at tick 300 of 400. That silent skip is the case `NOL_INCOMPLETE_TICKS` now rejects.

| | |
|:---:|:---:|
| ![Mammoth Strike title screen: EXTINCTION WAS A SAFETY MEASURE.](docs/mammoth-strike/01-title-tokyo-snow.jpg) | ![27.4 m Snow mammoth smashing through Tokyo: ROAR! Houses shaken: 13, thrown: 24](docs/mammoth-strike/02-tokyo-27m-rampage.jpg) |
| Title screen — Snow mammoth and calves, Tokyo | 27.4 m, 3161% power, 5/5 calves — ROAR! Houses shaken: 13, thrown: 24 |
| ![Stage 7 Tokyo briefing: Here they built toys that look like me. I will show them the real thing.](docs/mammoth-strike/03-stage7-tokyo-briefing.jpg) | ![Mini games menu, 5 of 8 found](docs/mammoth-strike/04-minigames.jpg) |
| 7. Tokyo — "Here they built toys that look like me. I will show them the real thing." | Mini games — 5 of 8 found |

Screenshots are from the current Windows build. **Steam page coming soon.**

## Ticket #9 experimental native/QA preview

This source-only release candidate is **not a general-purpose production release**. The two existing pinned arithmetic examples support native f64 calculation in C++17 and Rust (compile locally with an installed compiler). Python's standard-library adapter validates the pinned graph, sends exact binary64 operands as hex, invokes the native binary, and hashes the canonical numeric result. The JS oracle remains independent; the native backends do not implement the general NOL engine or independent hashing. No runtime LLM, remote API, dependency installation or automatic compiler download. Native binaries are local build artifacts, not distributed.

```sh
python3 build_native.py cpp
python3 build_native.py rust
python3 nol.py run demo.double.v1 --input '{"version":"1.0.0","value":7}' --backend cpp
python3 nol.py run demo.double.v1 --input '{"version":"1.0.0","value":7}' --backend rust
```

If a compiler/binary is absent: explicit UNSUPPORTED (nonzero exit), never fallback. Windows C++ can use g++ or a Developer Command Prompt with cl on PATH. Do not trust arbitrary binary manifests: build from reviewed source.

```sh
python3 nol.py list --all
python3 nol.py list --qa
python3 nol.py inspect qa.verify.manifest.v1
python3 nol.py run qa.verify.manifest.v1 --input '{"expected":[],"observed":[]}'
python3 nol.py run qa.validate.contract.v1 --input '{"schema":{"value":"number"},"value":{"value":2}}'
python3 nol.py run qa.dedup.ids.v1 --input '{"records":[{"id":"A"},{"id":"A"}]}'
python3 nol.py run notion.ticket.validate.v1 --input '{"id":"T9","speaker":"닷짱아","type":"보고","status":"진행","message":"검토 중","evidence":[],"claims":[]}'
```

QA operations are Python-only, caller-supplied data checks. Manifest validates metadata, no file traversal; ticket validates evidence *references*, not authenticity of real-world facts or free-text claims; duplicate checks apply to internal data IDs, not social targets. No automated posting, targeting, engagement farming, or detection evasion. Legacy `list` retains two nodes for JS/MCP compatibility; QA discoverability uses `list --qa` or `list --all`.

Run tests:
```sh
NOL_NATIVE_BACKENDS=cpp,rust python3 src/tests/test_ticket09_native_qa.py
python3 src/tests/test_ticket07_python_cli.py
node src/tests/test_ticket07_cli_mcp.mjs
```

On Windows PowerShell: set `$env:NOL_NATIVE_BACKENDS="cpp,rust"` and use `python` if `python3` unavailable.

Windows verification: Rust and MSVC C++ built from source; 44 inputs across both arithmetic examples matched JS/Python/Rust/C++ result and canonical SHA-256. 7 tests passed, 1 expected skip (missing-Rust branch verified on Linux). This is a two-example preview, not four general-purpose engines or a release; the full product regression gate remains unresolved.

### Compound workflow reuse preview

**VS Code, built for AI agents — save the capability itself, not just the output.** Explicit caller-provided stable workflow signatures resolve existing integrity-checked nodes first, preserving result hashes and zero runtime LLM calls. Unregistered repeatable workflows can trigger an opt-in reusable-node suggestion rather than an automatic model call. [Workflow preflight, CLI/MCP contract and limitations](docs/COMPOUND_WORKFLOW.md).

## T10 offline automation preview

The Python 3 standard-library interface provides eleven automation data contracts plus the advisory CLI route selector. Inspect and run the exact registered node IDs without Node.js or model API keys:

```sh
python3 ./nol.py list --automation
python3 ./nol.py run notion.poll_diff.v1 --input "$(cat fixtures/automation_priority/notion.json)"
python3 ./nol.py preflight --workflow '{"signature":"notion.poll_diff.v1","completed_runs":3}'
sh ./check.sh
```

`check.sh` is a **local synthetic test suite**, not a real polling job, email reader, sender, or external service connector. For real integrations, exit 0 means the bounded input was processed (which can legitimately be quiet); dispatch only if the documented `result.value.should_fire` flag is true. Exit 1 denotes malformed input or failed integrity, not quiet. The caller must verify source facts, retain authorized state, obtain permission, and perform actual connector actions. No real identities or credentials are bundled in the new fixtures.

The eleven original automation gates plus Notion room and approved promo idea capture are registered in both hash-pinned Python and native JavaScript runtimes. `python3 nol.py list --all` includes legacy arithmetic/QA and additional Python advisory/runner nodes; `node nol.mjs list --automation` shows exactly the JavaScript runtime's supported nodes. JS CLI/MCP execute those native JavaScript implementations; native Rust/C++ are independently compiled from source and require their corresponding binary manifest. Unsupported runtime/node combinations fail closed, never silently fall back. The optional GUI nudge hook is source-only and end-to-end GUI behavior is unverified. No automatic workflow history collection, implicit repeat detection, persistent learning, automatic node build, paid model dispatch, or automatic subscription task dispatch is implemented. An explicitly invoked separate status adapter can request supported read-only quota metadata; unsupported or unavailable evidence stays unknown. Explicit caller-supplied workflow counts are unverified metadata, not observed behavior.

See [T10 automation contracts and replay](docs/AUTOMATION_T10.md), [priority fixtures](AUTOMATION-PRIORITY.md), [route selector](docs/agent-cli-route.md), and [workflow reuse](docs/COMPOUND_WORKFLOW.md).

## Brand slogan

**AI도 솔직히 딸깍하게 해주고 싶다.**

**Let AI click once too.**
