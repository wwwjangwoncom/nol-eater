# NOL-EATER verification status

**Single source of truth for current scope, evidence and limitations.** Observed main `438f22a3e5441741c84695916287bba47f2613bf` on 2027-01-01 KST after ordinary [PR #17](https://github.com/wwwjangwoncom/nol-eater/pull/17) merge. The validated source was `07c12b55317e3a44180442bf8f993bbb14c2d28b`, and its tree is byte-identical to that main merge. Windows/Ubuntu/macOS hosted gates 21/21 succeeded, including the official rerun of the queued macOS proof job. Post-merge main-push checks were separately started; do not infer their result from the PR. Pages build/deployment succeeded and live root, demo, live_runner.mjs and demo_v2.mjs returned HTTP 200 with exact source bytes. The overview contrast changes in this follow-up are candidate evidence, not yet certified main.

## Latest integrated validation (exact source 07c12b5)
- The original pinned 98 regression entrypoints all ran in independent Windows clones with stock locale: 93 exit 0, five platform-specific native C++/T10 nonzero; the exact Linux clone independently ran all five successfully (8/8 complementary tests in total). This is 98/98 selected entrypoint coverage across supported OS, not a claim that every platform-conditional internal subcase executes on Windows. All nine prior genuine portability/DOM-adapter failures now pass, including 13/13 browser entrypoints. Windows matrix SHA-256 `6d8e337d095ad06ef8eb686ea02f579bc3735e9ce72c50408eb2a24852f4fd6a`; Linux matrix SHA-256 `bca3480ed2642825fb6e5494034b6f4ba3bfbeef48a171c2c73437cad85e2228`.
- CI exact scope: [public verification](https://github.com/wwwjangwoncom/nol-eater/actions/runs/53139774049), [dynamic UI scope](https://github.com/wwwjangwoncom/nol-eater/actions/runs/53139774046), [runtime graph](https://github.com/wwwjangwoncom/nol-eater/actions/runs/53139774162), [model router](https://github.com/wwwjangwoncom/nol-eater/actions/runs/53139774106), [native performance](https://github.com/wwwjangwoncom/nol-eater/actions/runs/53139774038), [design gate](https://github.com/wwwjangwoncom/nol-eater/actions/runs/53139774053), [proof/spec](https://github.com/wwwjangwoncom/nol-eater/actions/runs/53139774108). These are 21 PR jobs, not full product accessibility or release certification.
- Protected grader SHA `16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208`, historical audit and 03b unchanged. Actual scoped subscription Codex GPT-6.3 Astra write path verified; official automatic review route uses `--approve-for-me` without a duplicate explicit `--sandbox` argument. Host model-router remains read-only by design.
- External evidence limitations: inaccessible historical private refs, actual human drift recovery time, real device battery/long-duration measurements, and independent paid customer outcomes remain HOLD_EXTERNAL; do not manufacture these. Native warm median remains slightly slower than the Python baseline although measured Rust p95 and its former implementation improved.

## Public reference snapshot

| Scope | Observed status | Evidence and boundary |
|---|---|---|
| Current public CI at a355e8b | PASS (3/3 OS jobs) | [nol-v3 run 53126958533](https://github.com/wwwjangwoncom/nol-eater/actions/runs/53126958533), Windows 2022 and Ubuntu/macOS portable subsets; current selected gates only. |
| Registered design gate at a355e8b | PASS (3/3 OS jobs) | [design-gate run 53126958600](https://github.com/wwwjangwoncom/nol-eater/actions/runs/53126958600), registered static supported sample only. |
| Full existing NOL UI design gate | HOLD | Root [design_audit.json](design_audit.json): external_or_dynamic_asset; unsupported and unmeasured surfaces. Scoped shell dogfood evidence is in [reports/design-dogfood/README.md](reports/design-dogfood/README.md). |
| Static design replay | Scoped PASS / strict replay supported | Trusted fixed code independently measures specified emitted static HTML/CSS; browser absence, dynamic assets and unverified criteria are HOLD. [Scope](docs/design-gate-static-browser.md). |
| Historical strict audit | HOLD_EXTERNAL | Required original commit refs b705c2e and 468f69d unavailable in the examined local object metadata and bundle tips; no inferred historical PASS. [Boundary](docs/v33-historical-audit.md). |
| Production deployment / physical mobile / empirical commercial results | Not certified by this audit | Hosted source gates and emulated browser fixtures do not prove production availability, physical device evidence or commercial outcomes. |

## Local correction evidence (not a release or main merge claim)

- SPEC-001 exact tool list drift reproduced on a355e8b (10/11, exit 1); test/spec-only correction verified all six SPEC suites 74/74, JSON schema checker 6/6, ordinary manifest 32/32; original historic results retained verbatim. [Verification](docs/specs/VERIFICATION.md).
- Deterministic numeric example Python and Node.js both returned 42 with runtime extra LLM calls 0 and identical SHA-256 73475cb40a568e8da8a045ced110137e159f890ac4da883b6b17dc651b3a8049.
- Full 98-entrypoint legacy regression, test/spec correction 81b6a15: Windows 92 exit 0 / 6 nonzero; five C++/T10 platform cases passed on Linux (single-host 52/52 T10 SHA match), yielding 97/98 covered on supported OS and **one actual UI FAIL**: desktop repair rerun button intercepted by workspace minimap at 1280×720. Separate UI fix candidate d0ecd201ffab564a62b4275c662535edb61a2b9e independently retested the byte-identical original repair script: exit 0, all three desktop/touch-emulated mobile paths rerun SHA matched. This provides 98/98 cross-OS and selective candidate coverage, not a single exact final integrated green run; rerun the final merged candidate. Two complementary platform-conditional test families retain their initial skips with cross-OS coverage. See [sanitized regression evidence](reports/v3-legacy-regression-20270102.json) (raw logs private, test-generated historical receipt modifications confined to disposable clones).
- Historical metadata-only check, 2027-01-02: 130 local known NOL repo checks and 56 local bundle header checks completed, 0 matches for either required abbreviated ref. This does not cover bundle ancestry or offline backups. Keep HOLD_EXTERNAL.

## Historical benchmark evidence, not a universal performance claim

- [V3.2 fixed-denominator serial benchmarks](docs/benchmarks/v32/README.md): scoped planning, edit and native verified batch measurements. Verified Python was still faster than Rust on the historic batch fixture; later measurements are separate.
- [V3.3 local I/O proof](reports/v33-io.json): synthetic loopback HTTP / local files; expected deliberate HOLD separate from restoration, no observed silent corruption on that fixture. [Reproduce](REPRODUCE.md).
- [T12 A/B briefing fixture](docs/benchmarks/t12-ab/README.md): historical one-fixture comparison, not all LLM or all workloads.
- [Browser/LOD dogfood](reports/design-dogfood/README.md): real registered graph vs synthetic visualization fixtures are distinct; measured browser viewport/focus/contrast subsets, not whole application accessibility or physical mobile certification.

## Verification rules and protections

Never count an unavailable prerequisite, skipped OS, unexecuted command, synthetic result or human-only action as a PASS. Retain exact commit, result hashes, operation scope and raw logs in authorized private evidence. Do not publish private data or credentials, force-push, alter frozen tags, protected 03b or locked grader. Locked grader SHA-256 16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208. Historical workflow must remain strict.

The exact older top-level README, STATUS and HANDOFF bytes are retained under the [historical archive](docs/archive/2027-01-02-a355e8b/INDEX.md). Older candidate or release language in those sources is historical, not current.
