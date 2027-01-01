# Current SPEC verification (2027-01-02)

Scope: public main parent a355e8b915415ba6acd40da5164457359ad659d1 plus test/spec-only MCP batch contract correction. No runtime, protected grading evidence, production deployment or release tag updated by this correction.

Actual Windows Node v24.23.0 / Python 3.13.13:
- Before: SPEC-001 10/11, exit 1 (stale exact MCP tool list).
- After: SPEC-001 13/13, all six SPEC Node suites 74/74, exit 0, zero skipped. Added exact batch-tool schema, two repeated SHA-pinned synthetic records, row and aggregate receipts, and negative size/argument/unsupported-node checks.
- JSON schema checker: 6/6, exit 0. Original numeric CLI contract unchanged; 1,000-row and native/fallback tests are separate.

The old 72/72 report below is retained verbatim as historical evidence, not current full-product or release acceptance. The original pinned manifest and historical report are available at [a355e8b](https://github.com/wwwjangwoncom/nol-eater/tree/a355e8b915415ba6acd40da5164457359ad659d1/docs/specs). Current manifest refreshes only the three revised ordinary specification files; all other 29 entries are byte-identical to the previous manifest.

---

# Public v1.0-rc preview verification

**Not a product release.** This additive spec preview is based on public CLI/MCP preview commit `13aa5177302de0ff5804d97c161d692dd22af4ef`; it does not change public main, production core or protected 03b evidence. Public main baseline: `dd6bf5b9d12c4da98e56141442c8a07f9c54f5ae`.

Reproduced in an isolated Linux checkout with Node v24.24.0, Python 3.12.16 and jsonschema 4.26.0:

| Scope | Verified checks | Integration status |
|---|---:|---|
| SPEC-001 CLI / MCP | 11/11 | Existing two-node pinned implementation, Node stdio |
| SPEC-002 manifest | 8/8 | Reference seal; actual runtime source dependency |
| SPEC-003 version contract | 18/18 | Existing UniverseStore typed gate |
| SPEC-004 trace integrity | 11/11 | Reference hash chain plus existing trace localization: 25 verified and 6 inconclusive, twice |
| SPEC-005 capability | 15/15 | Reference guard around real NOL VM using mock host; not OS sandbox |
| SPEC-006 signed registry | 9/9 | Reference Ed25519 index and actual existing local registry install/tamper tests |
| **Total** | **72/72** | **Conformance checks only** |
| JSON schemas | 6/6 | Draft 2020-12 schema, example and unknown-field rejection |

```sh
NOL_SAFE_MODE=1 node --test docs/specs/tests/SPEC-00*.test.mjs
python3 docs/specs/tests/schema_check.py
sha256sum -c docs/specs/MANIFEST.sha256
```

The schema checker requires Python jsonschema; ordinary Python CLI preview use does not. No external LLM calls or payment were required for these verification runs. Historical full-product regression: Windows 50/57, prior Linux full-source checkout 47/57. Neither is a passing release gate. Full-product regressions were not re-run in this source-only public preview; native/GUI deployment and general-purpose sandbox claims remain unverified. Do not merge or release until the product gate is resolved.

Locked grader SHA-256: `16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208`; verified against the checked-out bytes and public main. Protected evidence paths were not modified. No private source archives, internal status/evidence, workspace paths, account data, private keys or credentials were added.
