# V3.3 hardening report

Baseline: `94d3d510599e05e7284f246d32aab0e5eca494cc` (public main). Branch: `feat/v3.3-hardening`. This report records the local evidence at the candidate boundary. The final PR and its check runs are the source of truth for hosted outcomes, not a self-attested status in this file.

| # | Status | Verified work / remaining limitation | Evidence |
|---|---|---|---|
| 1 | PARTIAL | Same-machine 1,000-record verified batch, 30 repeats per arm: Python still faster. Candidate native optimization not shipped, despite lower Rust median. | [native report](../reports/v33-native.md), [raw samples](../reports/v33-native.json) |
| 2 | PARTIAL | Both historical refs remain missing: 105 local checkouts, 44 bundle header tips checked. Original dispatch-only historical audit unchanged; ancestry/offline backups not fully verified. | [historical boundary](v33-historical-audit.md) |
| 3 | PARTIAL until final hosted checks | Added macOS portable job without weakening Linux/Windows; all current jobs also execute real I/O proof. First setup commit has Ubuntu/Windows checks green and macOS queued at time of writing. See final [branch Actions](https://github.com/wwwjangwoncom/nol-eater/actions?query=branch%3Afeat%2Fv3.3-hardening). | `.github/workflows/nol-v3.yml`, `tools/v32_public_ci.py`, `tests/test_v32_release_gate.py` |
| 4 | COMPLETE (local fixture) | Real loopback HTTP and temp-file faults: 8/8 isolated; 7 restored corrected original; one intentional UNKNOWN/HOLD; one actual effect, zero silent corruption observed. 10K exact address lookup measured. | [I/O evidence](../reports/v33-io.md), [JSON](../reports/v33-io.json) |
| 5 | COMPLETE | README local proof command, Python/n8n/LLM/NOL capability comparison without unmeasured comparative speed claims; historic GIF/video retained. Dependency installation excluded from 10-second experience. | [README](../README.md) |
| 6 | COMPLETE for package; cross-OS verification depends on hosted checks | Repro instructions, JSON/MD receipts, issue template, exact deterministic SHA gate, no credential/LLM requirement once dependencies installed. | [REPRODUCE](../REPRODUCE.md), `tests/test_v33_io_probe.py` |
| 7 | HUMAN WAIT | Public MIT, About/14 topics accurate, 0 stars/0 forks observed. Legacy social preview retained; new neutral candidate PNG prepared and verified. Awesome-list eligibility/prior PRs documented. No votes, duplicate PRs, account changes. | [repo readiness](v33-repo-readiness.md) |
| 8 | HUMAN WAIT | Conditional human-written channel briefs and local proof facts. r/Python standalone showcase blocked by current rule; other destinations need author eligibility and policy validation. HN/LinkedIn official recovery only; no posting. | [launch pack](launch-pack-v3.3.md) |
| 9 | COMPLETE (hypotheses only) | Three price/value hypotheses, target customers, minimum experiments and rejection risks. No revenue claim. | [monetization](monetization-v1.md) |
| 10 | HUMAN WAIT | 2FA actual account enrollment unverified, human activation only; X lock rules, cloud fallback, pre-push scope documented. | [operations](ops-checklist.md) |

## Actual local evidence

**Verified batch:** 1,000 synthetic records × 30 per arm, warm whole verified dispatch (interleaved, same machine; not comparable across machine/load to V3.2 historical 26.73/29.95 ms).

| Arm | Mean ms | p50 ms | p99 ms |
|---|---:|---:|---:|
| Baseline Python | 46.9965 | 47.0161 | 57.1261 |
| Baseline Rust | 51.9083 | 51.6558 | 68.6168 |
| Experimental Python | 46.3371 | 46.9997 | 54.7869 |
| Experimental Rust | 48.2520 | 47.6004 | 58.1562 |

Experiment reduced Rust median by 7.85%, but Python remained 0.6007 ms faster. 120,000 exact results, SHA `6e9c1a5a1a0c77d3cd5889119d2038dc0a07220461d1040a1ce991fa6e068650`, observed silent corruption 0. Runtime changes rejected, evidence kept. Instrumented phase times are nested, not additive. No native whole-batch victory claim. A second interleaved N=30 repeat produced baseline Python p50 48.493 ms/Rust 55.602 ms, experimental Python 48.509 ms/Rust 50.359 ms. Across both runs 240,000 exact verified results; the same conclusion held. [Repeat 2 raw JSON](../reports/v33-native-repeat2.json). The unshipped candidate patch is preserved for review.

**I/O:** synthetic loopback HTTP and local temporary files, 8 cases: timeout, 429, 500, malformed JSON, truncated HTTP body, schema drift, partial file, interrupted durable side effect. Seven corrected-original recoveries; ambiguous side effect remains HOLD (codes 4/4) and executed once. No production traffic. The schema guard is fixture-specific, not generic platform interception. Result SHA `e53c1de08b09fd96eb3ab0ce8bd383698ae5edae60b0a9077c568cdfd8f35980`; wall 1.029807 s; runtime LLM calls 0. Discovery: 10K nodes, 100 exact ID lookups × 10 rounds, median linear 21.019950 ms, indexed 0.055950 ms; graph build 8.9216 ms, primed first selective 4.1157 ms, warm 0.0174 ms. These are exact-ID lookup measurements, not semantic or remote discovery.

## Implementation assignment receipts

Claude Code Pro authenticated via existing claude.ai subscription; no separate API credit purchase.
- Opus requested for native: actual CLI invoked; timed out/canceled exit 1, no final model/usage or source edits confirmed. Scoped direct fallback tested and rejected runtime patch.
- Sonnet requested for fault/repro: actual CLI invoked; timed out/canceled exit 1, no final model/usage or source edits confirmed. Scoped direct fallback created tested harness.
- Haiku requested for CI/ops: actual response model was **claude-sonnet-5-5**, exit 0, 39.086 s; 10 input, 32,530 cache creation, 130,036 cache read, 5,450 output reported. Applied CI/docs after review; not counted as Haiku.
- Fable 5.2 requested for launch/monetization: exit 1, credits_required, 0 reported tokens; no credits purchased. Subscription Sonnet 5.5 fallback exit 0, 71.452 s; 10 input, 40,788 cache creation, 122,977 cache read, 9,392 output reported. Applied docs after rule verification. List-equivalent prices are not actual charges.
- Management: separate scoped parallel tasks, root verifies source diff, current tests, exact evidence and PR. No provider/model list is counted as actual execution.

No external promotion, votes, account security change, tag rewrite, force-push, or merge was performed. Historical HOLD is not success.
