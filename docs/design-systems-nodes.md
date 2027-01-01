# Design system nodes (offline, 1 node = 1 role, detachable)

Seven `design.*` automation nodes answer design-system questions offline from a SHA-256 pinned bundle of **official public sources** (retrieved 2027-01-01): Apple HIG (title/URL/topic references and short factual rules only; no source abstracts/component summaries), Google Material 3, Microsoft Fluent 2, IBM Carbon, Atlassian Design System, Ant Design. No network, no caller filesystem paths, no persistent state, no external LLM calls.

- Module: `src/cli/design_systems_nodes.py` (pinned in `nol.py` → `AUTOMATION_PINS`)
- Bundle: `src/cli/design_systems_data/` (14 JSON files, `manifest.json` pins every file's bytes + SHA-256; the module pins the manifest SHA-256)
- Fixtures: `fixtures/design_systems/*.json`
- Tests: `python3 -B tests/test_design_systems_nodes.py`

## Nodes

| Node | Role | Input (keys) | Output highlights |
|---|---|---|---|
| `design.source_search.v1` | 출처 검색 | `{query:{keyword|text?, system?, topic?}, limit?}` | `matches[{system,title,topic,kind,url,score,abstract?}]`, `total_matches` |
| `design.rule_lookup.v1` | 목적별 단일 기준 체계 규칙 | `{purpose, platform?, constraints?}` | `baseSystem`, `fallback`, `rationale`, `mustFollow[]`, `doNotMix[]`, `mixingPolicy`, `accessibilityFloor` |
| `design.token_lookup.v1` | 디자인 토큰 조회 | `{system, kind?, theme?, name?, limit?}` | `tokens` (flattened map or list), `count`, `returned`, `note` |
| `design.component_select.v1` | 컴포넌트 선택·안티패턴 | `{need, platform?, system?, limit?}` | `matches[{system,id,name,role,url,score}]`, `rolesDetected`, `antiPatterns[]` |
| `design.a11y_audit.v1` | 접근성 검수 | `{checks:[{foreground,background,textSize?,id?}], ui?:{focusVisible,keyboardReachable,ariaLabel,touchTargetPx,platform}}` | WCAG 2.x contrast ratios + AA/AAA verdicts, `uiChecks[]`, `overall` |
| `design.responsive_audit.v1` | 반응형 검수 | `{system, viewportWidth, layout?:{columns,gutterPx,marginPx,touchTargetPx,platform}}` | `breakpoint`, `findings[{check,status,expected,actual,source}]`, `overall` |
| `design.system_suite.v1` | 참조 전용 슈퍼노드 | `{action?: "list"\|"plan"}` | 개별 노드 6종 ID 참조, `graph.edges`, `detachPolicy`, `steps[]`(plan) — 로직 없음 |

All nodes return `extra_llm_calls: 0`; `nol.py` wraps them in the standard `python-automation` envelope with `result_sha256` over the canonical JSON value. Invalid input raises a schema error (CLI exit 1). The suite node references leaf node IDs only; detaching any leaf keeps the others runnable.

### Input limits

- text fields ≤ 120–200 chars; `limit` 1–200 for tokens, 1–50 for source search, 1–30 for components; `checks` 1–200 color pairs; `viewportWidth` 1–10000; `constraints` ≤ 8.
- Colors accept `#rgb` or `#rrggbb`. `textSize`: `normal` (AA 4.5 / AAA 7), `large` (AA 3 / AAA 4.5, WCAG ≥18pt or ≥14pt bold), `ui` (non-text AA 3).

## Call examples (actual runs on this branch)

```bash
python3 -B nol.py list --automation
python3 -B nol.py inspect design.token_lookup.v1

python3 -B nol.py run design.source_search.v1 --input "$(cat fixtures/design_systems/source_search.json)"
python3 -B nol.py run design.rule_lookup.v1 --input "$(cat fixtures/design_systems/rule_lookup.json)"
python3 -B nol.py run design.token_lookup.v1 --input "$(cat fixtures/design_systems/token_lookup.json)"
python3 -B nol.py run design.component_select.v1 --input "$(cat fixtures/design_systems/component_select.json)"
python3 -B nol.py run design.a11y_audit.v1 --input "$(cat fixtures/design_systems/a11y_audit.json)"
python3 -B nol.py run design.responsive_audit.v1 --input "$(cat fixtures/design_systems/responsive_audit.json)"
python3 -B nol.py run design.system_suite.v1 --input "$(cat fixtures/design_systems/system_suite.json)"
python3 -B tests/test_design_systems_nodes.py
```

Verified fixture results on the corrected bundle (`result_sha256` of the output object, `python-automation`, `extra_llm_calls: 0`): independent audit-hook run denied socket and process launches; all seven succeeded with zero attempted socket/process events. Six fixture hashes are unchanged; suite hash changes with the new manifest pin.

| Node / fixture | Key output | `result_sha256` |
|---|---|---|
| `design.source_search.v1` `source_search.json` | `total_matches: 29, returned: 3`, top `https://m3.material.io/components/all-buttons` | `3da1f618c59ffc28a90fcaa35b457893b3b7d58b4076cec61cc2b2e3d68d7fff` |
| `design.rule_lookup.v1` `rule_lookup.json` | `baseSystem: "ant-design"`, `fallback: "ibm-carbon"`, `systemStatus: "verified"` | `1d6cf571e07daa12d41f1df1304c898458aacca0f2f353af0e9be224748c047b` |
| `design.token_lookup.v1` `token_lookup.json` | M3 light color `primary: "#6750a4"`, `background: "#fef7ff"`, `count: 49` | `a585ec33113f301f54b3cd0aa34055aa42e37468b53dd8929dcfac9d11328842` |
| `design.component_select.v1` `component_select.json` | `text-field` #1 (`score 15`), `total_matches: 12`, anti-patterns included | `d6e4566df4c781c258e85941799ff598a8a1ea73eb61b4f7b99195f29a464c73` |
| `design.a11y_audit.v1` `a11y_audit.json` | `#FFFFFF/#1677FF → 4.10` AA FAIL(본문), `#000000/#FFFFFF → 21.0` PASS AAA, `#CCCCCC/#FFFFFF(ui) → 1.61` FAIL, `overall: "FAIL"` | `218c1d77f81946dc62d24eae20ac80a4bd044af16d5475939b0e7d8e798ad9f4` |
| `design.responsive_audit.v1` `responsive_audit.json` | Carbon 800px → `md` (8열, 마진 16, 거터 32), 5 findings all PASS | `b9793627dca992ffa0198a94e2ff9ecd3e6c9a7cb7fae7f8b2e3f2bb9df15be4` |
| `design.system_suite.v1` `system_suite.json` | 6 leaf refs, 6-step plan, `suite_kind: "reference-only"`, `manifest_sha256` pin | `57511d9bc4530e96c02fde799db8036b9ba0c3d84edf43571bd083acfd151669` |

Test run output:

```json
{"status": "PASS", "test_groups": 9, "assertions": 436, "nodes": 7, "runtime_extra_llm_calls": 0, "network_calls": 0}
```

## Bundle contents and provenance

`src/cli/design_systems_data/manifest.json` (SHA-256 `4eaa96fb1b3b91deda118f77fcaeef79aaca55979697e525bcf7f6a3371369bb`) pins 14 files (727,536 bytes):

- `tokens/*.tokens.json` — normalized tokens for material-3, fluent-2, ibm-carbon, atlassian, ant-design (official sources only; Apache-2.0 / MIT).
- `rules/apple-hig.rules.json` — Apple HIG index-derived rules (44pt target, contrast table, Dynamic Type default sizes, 8 principles); The Apple reference index has had all source abstracts and duplicate component summaries removed; factual rule fields remain.
- `components/*.components.json` — component indexes + anti-patterns with source URLs per system.
- `common-rules.json` — purpose→single base system selection rules (10 purposes, mixing policy, accessibility floor).
- `topic-index.json` — 1,508 cross-system entries classified into 17 topics for source search. Apple HIG search is limited to title/URL/topic; keywords found only in removed source prose may no longer match.

Upstream license copies, pinned source URLs and license scope: [Third-party source notices](design-systems-third-party.md). Site content rights remain separate from upstream package licenses.

## Integrity and limits

- `nol.py` pins this module. On first access, the module verifies the manifest's length and SHA-256; each requested data file is then checked against the manifest's length and SHA-256 before decoding. Reads are bounded by the pinned length plus one byte. Only the files used by that operation are verified at runtime, and verified in-process snapshots are reused without re-reading disk. Returned data is detached from cached snapshots. A pure accessibility calculation does not read the bundle. The suite is a reference-only manifest description, not a whole-bundle integrity receipt. For an independent check of every file, run the bundle assertions in `tests/test_design_systems_nodes.py`.
- Responsive verdicts cover only the supplied properties and available factual rules. `FAIL` means a checked constraint failed; `HOLD` means at least one supplied property lacked a factual rule (`NOT_CHECKED`), or no check could be made. Apple size-class `INFO` is explanatory and does not invalidate a separately checked target size. `PASS` is not a full layout inspection or a screenshot-level accessibility certification.
- No existing UI/engine/grader/historical-audit files were modified; `src/grader/grader_worker.mjs` SHA-256 stays `16bfda02…b21208`.
- The 436-assertion suite and provenance/boundary tests are explicit cross-platform CI gates. The public CI subset is not a substitute for full regression verification.
