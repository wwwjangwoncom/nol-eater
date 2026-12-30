# NOL-EATER — live interactive demo correctness upgrade (2026-12-28)

## V3.3 hardening candidate

Base: public main 94d3d510599e05e7284f246d32aab0e5eca494cc. Candidate branch: feat/v3.3-hardening. Changes require exact-candidate current-public Ubuntu, Windows and macOS checks; historical audit remains separate HOLD. No production deployment, main merge or new release tag is authorized by a green candidate. See [reproduction](REPRODUCE.md), [operations](docs/ops-checklist.md), [historical proof boundary](docs/v33-historical-audit.md), and the hardening report for verified measurements.

## V3.2 performance candidate
Public CI (`nol-v3`) validates all current runner-supported gates, with Docker smoke on Ubuntu and native MSVC build on Windows. Historical full-release audit remains independent and manually triggered; unavailable private refs are HOLD, not passed. Public CI green is not a full historical release certification.

See [serial measured comparison](docs/benchmarks/v32/README.md). Public-history candidate is separate from private restoration. Existing protected assets, original tags and grading evidence remain unchanged. Native batch, transactional incremental planner, recovery and lazy LOD are real; old legacy history gates remain explicit HOLD. No production deployment claimed.


Public base: `18e761dc1df98b331c65172722dc6981d5c80acc` (v2.0). The upgrade is scoped to the GitHub Pages browser playground and its acceptance tests. The native runtimes, locked grader and verified 03b are outside the change set.

## Correctness and reuse
- Broken chain/required input is not PASS; independent complete pipelines can execute; unused nodes remain dormant. Explicit named ports reject ambiguous wiring, cycle/contract/invalid endpoint errors and isolate downstream failures.
- Stable result SHA is separate from timing/receipts. 100 identical runs and 100 shuffled node/edge-order runs passed; the old real browser baseline produced 5 distinct result hashes for 100 unchanged outputs.
- Numeric source, ordered add/merge, compare, eager select, validation, collection, aggregation and bounded retry/explicit fallback are real local operations. A failed retry remains a failure; fallback retains the original localized fault and does not hide it.
- Cache/selective execution preserves stable node IDs, catalog/version fingerprints, graph dependencies and provenance. Supernodes in this browser demo are versioned group references; collapse/reuse/expand does not flatten, copy or destroy inner nodes. Group execution runs only the selected upstream closure, not unrelated nodes.
- Adaptive workspace camera/minimap, local autosave, restore, JSON export/import, structural link sharing, copy/paste, undo/redo, safe group refs and actual numeric parameters. Untrusted import/share has byte/resource validation, not the former six-node editing cap.

## Verified measurements and acceptance
- Engine: 26/26 PASS, 100 identical + 100 permutation runs. Scale fixtures 7/10/100/1,000 nodes in 0.879/1.041/7.855/91.104 ms on a single integration run, not a universal benchmark.
- Workspace schema: 4/4 PASS including 1,000-node roundtrip and negative cases. Real Chrome editor test: repair, group refs, autosave/reload, copy/undo/redo, camera, Korean control, share, JSON download, 12-node canvas and no horizontal overflow. Real numeric 7 + 11 = 18 with a named merge, same SHA after reload.
- Independent frozen browser QA: 12/12 PASS including 100 repeated hashes, severed chain rejection, wiring-order regression, 1,000 executed / 1,000 reused on rerun, group reference subset and real touch emulation detach/reattach. Baseline and measurement harness: `tests/test_live_demo_acceptance.py`. Historical cold 1,000-node browser fixture 74.5 ms engine / 127.8 ms including UI, reused 62.8 ms / 102.1 ms; timing is fixture- and host-specific.
- 100K synthetic visualization vs 135 actual registered nodes clearly distinguished; 4/4 desktop + mobile-emulated combinations PASS, empty view recovery and cursor anchor error 0, labels overlap 0, idle renders stop. Moving desktop fixture draw median 2.75→0.75 ms (single scoped comparison); overview per-render desktop is not always faster. See `docs/benchmarks/lod-p2/`.
- Existing currently applicable demo phases 2–7, overview/detail and mega viewport (390/768/1440/1920 widths, all 10 example cards) exercised with unchanged substantive assertions; stale route and observable HUD assumptions repaired. Older pre-v2 toy tests still fail because their #run/#operation fixtures are no longer the deployed entrypoint, not counted as PASS.
- Runtime local demo LLM calls: 0 (browser JS execution only). Development model requests actually used Gemini Carbon Low (19,007 provider-reported tokens), Neon Medium (29,787), Helium Low (14,977); Neon High/Carbon High native-edit attempts did not produce source and are not credited as implemented. No new paid API call.

## Limitations / release gate
- Browser JS demo, not full native 4-language runtime parity or universal remote installation. Real graph is 135 identities; 100K is synthetic visualization stress fixture, not 100K executed programs.
- Eager condition selects a value; lazy conditional branch elimination remains HOLD. Group references are scoped to their workspace; full cross-project reusable executable package installs, remote runner and shared dependency uninstall beyond this browser graph are not claimed.
- Saved graph/export stores typed catalog-defined numeric/boolean/enum data, not arbitrary private source or credentials. Share URLs are structural and bounded; review before sharing.
- Physical mobile, real pinch gesture, long battery/memory profiling, comfortable tiny port touch without zoom, exhaustive localization audit and full native regression are not verified. Mobile touch on emulator passed (zoom for tiny fitted ports). Existing native files and verification history are unchanged.
- GitHub Pages deploy only after fresh browser integration acceptance; production HTTP/build/asset SHA and fresh session verification are recorded separately. Do not mark unverified changes complete.

---

# NOL-EATER v1.0 source release — verification status

- 13 nodes, 52/52 distinct fixed language/fixture SHA matches (Windows Python/JS/Rust; Linux Python/JS/C++). Core nodes unchanged by 35b7586 UTF-8 correction; actual orchestrator tests passed supported lanes on both hosts, absent native tools HOLD. Generic 26-assertion orchestration test passed; Windows standalone Rust linker missing, separate from native Rust automation. Oversized Windows argv negative harness blocked at OS boundary; passed on Linux.
- Notion room, transport and secure launcher: 40 tests, 38 passed, two expected platform skips. Live authorized read/insert and duplicate prevention verified. 39 rows, 37 valid, two explicit acknowledged quarantines; future edits invalidate acknowledgment. Existing source rows not edited.
- Locked grader SHA-256 16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208; original portable 03b manifest 79/79 matched, all 80 files present. Historical private Windows product 57/57 separate, not a freshly rerun public release suite.
- Actual launch demo 1920x1080 30fps 24s, rendered 8.718s via existing NOL geometry bridge, 0 extra runtime LLM calls; full decode and downloaded SHA verified: 932438590f97c51d7064be48ca8f04b08a53fbe9074308d3730257180f7275b0. Actual synthetic CLI 0.150ms node / 109.6ms full process. 44.85s six-node report is operator-reported without independent public raw receipt.
- Launch copy under docs/launch-v1.0, drafts only. Two official Gemini models separately reviewed the release documents; these are design/review calls, not runtime measurements. No public social posting.
- Source-only release; historical full desktop/native coverage remains limited, no secrets or private project data included.

## 2026-12-28 — T12 exit front door isolated preview
- Main release baseline f6f78f8eb5c1b435c8564ecf09f51f6df7e92807 and annotated v1.0 18f273c3 unchanged. No public Pages deployment, package-registry publish, or external social posting.
- Quickstart: local Python entry point and standalone source-only .pyz. Actual Windows clean directory, existing Python, empty PATH, repeatable build and tamper/duplicate/traversal guard, 50KB input test. Integrated package test 1/1 suite PASS; measured 0.288–0.301s local and 0.995–1.091s packaged including startup; package SHA e384af220af60e251fd53285eede0cb9b17377c4461cdea2b1e9893477105577 before adding catalog-refresh module. No bare OS/Linux/macOS install claim. Build final artifact again after last pin change.
- B matched synthetic briefing work: three sequential actual NOL CLI chains and three real Gemini Neon Medium official subscription turns. Both 3/3 exact semantic SHA a3b9277420c7edc31b0a7d0f48ae52797b3fc1aa6028846866affa1c856dc20f; recorded NOL median 0.403568s vs Gemini 22.9099s (56.77x on one fixture only), provider tokens 50,541 vs runtime LLM calls 0; final branch no-model replay separately 3/3 median 0.483712s. No-provider-tool absence independently proven; no invoice readback. 30 sec actual NOL-rendered 1080p MP4 private backup, SHA ec50da4e2ce598857562386ee1ad9c0cbedc1d3af23a29fad94c09bff5d7a6ee. Public-safe benchmark evidence and offline replay in docs/benchmarks/t12-ab.
- C browser static viewer uses byte-identical released interpreter and registry, real arithmetic source + SHA; Codex GPT-6.2-Sol actual review found stale receipt and SRI scope issues; fixed and validated Windows headless Chrome 7 runs/5 exact CLI value+SHA comparisons, stale/invalid/tampered blocked, mobile no overflow, external requests/page errors/runtime model calls 0. Host browser test node tests/test-browser-headless.mjs; no public deployment.
- Actual diverse model evidence (development, not runtime): AGY Helium Low quickstart; Neon Medium A/B/dispatch planning; Hydrogen Medium independent recurrence design; packaged Windows Codex GPT-6.3-Astra actual turn (repo review HOLD) and GPT-6.2-Sol successful text-only review. CLI startup recovered via official packaged Windows binary, not credential copy. Model selection must use fresh official listings and shared quotas rather than a fixed list.
- Extra user-approved dispatch inventory/status/failure gate 33 cases x2 actual Py/JS 66/66. Pure supplied-evidence gates, no external action or automatic retry. Native not verified; explicit HOLD. No protected engine/grader/03b changes.

- Dynamic catalog refresh added: actual official Windows AGY models and usage, Codex model/list/account rateLimits read-only. 23 AGY model IDs (shared quota groups, not separate buckets per model) and 9 Codex IDs, both authenticated. Two consecutive snapshots found 0 adds/removals/changes. Pure diff Python/JS 24/24 plus 3 host parser/approval checks. Future overage/route unknown HOLD; no model calls or payments. Standalone Claude/Gemini official metadata unavailable HOLD; no fixed model-ID allowlist. Host lookup only after explicit metadata approval.
- GitHub Pages static preview authorized 2026-12-28. Existing official Pages source is gh-pages; existing published root will be preserved by deploying the exact demo files under an isolated path on gh-pages. No public community publication.

- Final integrated .pyz after catalog-refresh pins: actual two identical builds, 813,835 bytes, SHA 684083fa6ec61535fdb94be343ec9015285b6326dfcace45b575eef35371c517. Final Windows clean cwd/PATH-empty whole process 0.289–0.320s local, 0.946–1.070s standalone; 1/1 harness suite PASS. Actual package invocation PASS. No runtime LLM or network.
