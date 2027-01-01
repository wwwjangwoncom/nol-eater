# Model execution / independent audit

Public repository only; no credentials, PATEC or AI-IDENTITY private records. PC subscription CLI, no additional model API configured. Billing invoices not independently measured. Direct Claude Code auth status reported loggedIn=false (exit 1); direct Codex launcher unavailable (missing Windows optional dependency, native launcher failed). No claim either direct CLI executed a model. Antigravity 1.6.7 listed 23 models; observed Gemini weekly 89%, 5h 99%; Claude/GPT shared category reported 100%/100%. See [roster](cli-roster.json).

| Work | Actual requested model and provider-reported result | Applied work / limitations |
|---|---|---|
| PR #9 audit | AGY Gemini Neon Low, exit 0, 37.22s, 20,266 reported tokens | Reviewed per-file pins, verified snapshots, unverified responsive checks; code on audit fix PR #10. Initial Neon attempt was plan only, not counted as review. |
| Gate architecture | AGY Claude Opus 5.5 High, SUCCESS, 9,936 reported total tokens | Proposed 8 acceptance invariants. Architecture guidance only, not code review. |
| Gate scanner implementation | AGY Claude Sonnet 5.5 Medium, SUCCESS, 11,052 reported total tokens | Scanner output applied and refined to tools/design_gate_css.py, static source binding. Partial Carbon attempt timed out and no attributable code was applied. |
| Independent gate review | AGY Gemini Helium Medium, exit0, 52.641s, provider total 25,012 tokens | Read-only review; reproduced and independently retested six bypasses, all blocked exit1 in corrected candidate. No review model source edits. |
| UI shell proposal | AGY Gemini Carbon Low, exit0, 32.348s, provider total16,210 | Selected Carbon g100/white shell, square controls, focus, responsive wrapping. Implemented in tools/design_dogfood_shell.css and generated docs/design-system.css; measured actual browser results. |
| UI screenshot cross-review | AGY Gemini Helium Low, exit0, 16.169s, provider total19,565 | Reported reading 3 real PNGs, flagged mobile nav clipping and density. Independent visual QA. See [UI detail](model-audit-ui.md). |

Provider did not echo resolved model IDs for every invocation; names listed are explicitly requested identifiers, not inferred resolved models. Other changes were performed by local deterministic routines/agent code and parent integration, not claimed as external-model-authored.

Runtime: actual 7 design CLI fixtures independently denied socket/process audit events: zero attempts and zero runtime LLM calls. UI measurements use local browser plus NOL calculation. Browser certificate is limited to supported static source and independently replayed observations; legacy dynamic UI must HOLD when evidence is incomplete.

Final integration: browser strict static example proof 10 measurements, source SHA bfd0fcb669f495772ab7d01b5490fa42b7b08193500be627cbee324c2770ba35, proof SHA add134e566f934b7a37c4610be1b6a5492b5390e7acc79ae836284701f24e285 (Chromium159.0.8154.113). Browser prefers-light/dark settings independently tested; example itself has a light palette. Full legacy UI HOLD. Independent exact earlier snapshot 762cea1 regression 17/17 exit0 (receipt SHA 88b0318c3edb5df5f5de660cd34724bfc482243610652a8ac8df6acffbd3ca01), includes Node and GUI tests. Mobile navigation follow-up measurements 65 routes: 10 overflow -> 0; 12/12 browser replay.
