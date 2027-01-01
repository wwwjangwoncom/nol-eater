# NOL-EATER design dogfood (isolated UI track)

Base: public main 7db4de6bb21df52cb623bd064dd82685f019be15; no push, merge or deployment. Official source and design.rule_lookup.v1 selected IBM Carbon dense web console (g100 / white), not a blend of multiple systems. Scoped visual migration, not full Carbon certification.

## Applied
- Generated docs/design-system.css, exact values from 41 actual NOL CLI calls across seven design roles. Carbon white/g100, typography, spacing, square radius (actual next-preview token), source-supported breakpoints. No vendor web font fetched. Responsive sizing and visible shell focus. Native fixed asset servers use embedded copies of the same generated CSS.
- All 16 HTML surfaces reviewed and given common shell styling/theme control. Landing page neutral body/cards/install blocks/CTA switch. Graph geometry, execution payload, semantic visualization colors and legacy body styles elsewhere not falsely presented as migrated. High contrast mode remains separate and takes priority.
- Reproduced guide/debug viewer overflow and native front-end horizontal clipping repaired. Replay control heights repaired. Three measured white-shell contrast failures corrected.

## Actual measurements
| Gate | Before | After | Scope |
|---|---:|---:|---|
| Browser route x width | 80 | 80 | 16 pages, 390/768/800/1280/1440 px |
| Document overflow | 8 | 0 | measured scrollWidth |
| Sampled controls below 24px | 44 | 0 | header/nav/run/chat subset |
| Sampled below preferred 44px | 600 | 549 | WARN; not all controls sampled |
| Visible opaque text | -- | 2,038/2,038 AA | 75 unique pairs, 358 unresolved excluded |
| First-tab visible focus | -- | 80/80 | one focus per route, not full traversal |
| Native front-end bridge errors | 5 | 5 | HOLD, API host absent |
| Runtime design nodes | -- | 7/7 exit0 | socket/subprocess audit hook: zero attempts, LLM0 |

Initial post-migration sweep caught 3 fails (native light pills and workflow eyebrow). Native routes rerun after correction, final 2,038/2,038 measured AA passed. No universal accessibility claim. Exact HTTP errors recorded. /api/universe and /api/selfhost/status 404 in browser-only desktop front-end, not missing styles. Actual Node workflow host served real UI. Standalone preview optional private-local model/resource manifests absent; existing fallback executed; no private files read.

## Reproduce
- python -B tools/design_dogfood_tokens.py
- python -B tools/design_dogfood_cli_offline.py
- python -B tools/design_dogfood_browser.py after
- python -B tools/design_dogfood_contrast.py

Playwright + Chromium required; network routes deny non-local traffic. Before baseline produced on exact public base before applying style changes. Native stylesheet mount corrected and workflow Node UI host used. Final two native pages rerun after contrast fixes; remaining 14 retained measured results as last rule changes are native-specific. No physical mobile or production page tested.

## Remaining HOLD
Global source gate intentionally inventories all relevant files under docs, demo-split, src/ui and src/universe/preview; existing literals and actual grid conformance remain HOLD, do not whitelist. design_plan.json declares actual landing screenshots and 75 real color pairs, not a self-certified full-app audit. reports/design-dogfood/design_audit.json is independent receipt, not integrated gate generated output. Other than landing, "Light shell" toggle intentionally controls chrome while legacy visualization body keeps previous palette. Mobile navigation now wraps without horizontal scrolling; proof-card density and taller mobile header remain UX limitations. Graph is below first viewport on mobile. No runtime, engine, historical data, grader or private manifests changed.

## No hidden horizontal navigation (follow-up)
Unlike document overflow alone, nav scrollWidth/clientWidth and clipped child bounds were measured on the same 13 possible affected surfaces at all five widths. Internal navigation overflow rows 10/65 -> 0/65; all 8 scene buttons, including Live Wire Lab and 100K LOD, visible at 390px. Document overflow 0/65 and under24 control samples 0/65 retained. The earlier rail was replaced by wrapping at <=800px; this increases mobile header height and is not a compact-menu redesign. Recomputed visible opaque contrast 1,572/1,572 AA, unresolved 332; full certification HOLD. Graph acceptance re-run 12/12 exit0, actual 100 runs one SHA, mobile touch PASS. See nav-before/nav-after receipts and corresponding screenshots. Prior 80-row whole-surface proof is preserved for initial shell; this is the exact narrow follow-up on the affected pages.
