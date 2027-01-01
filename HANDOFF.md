# NOL-EATER handoff

Read [STATUS.md](STATUS.md) first. It is the authoritative verification status register, including HOLD/FAIL and historical boundaries; do not duplicate or silently upgrade it.

## Work sequence

1. Identify exact repository commit and current user-authorized target; read the affected project rules and preserve original files. Use an isolated branch/worktree or fresh clone. Never force-push, rewrite frozen tags, modify protected 03b or the locked grader.
2. One node, one role. Supernodes are immutable versioned graph references; preserve identities, inputs, addresses, dependencies and exact contracts. Keep deterministic runtime receipts separate from model work and external side effects.
3. Run the relevant real entrypoint(s), then explicit regression and gate tests in clean verification checkouts. Record exit code, exact commit, artifact/source SHA-256 and limits. Keep native builds and temporary evidence outside tracked source. Measure performance serially, not concurrently with CPU-heavy tests.
4. For a registered/scaffolded UI project, maintain design_plan.json and use official offline design nodes to choose a single base system. Follow AGENTS.md and CLAUDE.md. Regenerate audit and check; unsupported dynamic assets and unverified criteria remain HOLD. Do not bypass the gate or substitute a static sample for full product certification.
5. Update the single [STATUS register](STATUS.md) with fresh evidence; preserve superseded documentation in the historical archive. Verify source, tests and protected hashes before ordinary reviewed PR; no merge/deployment/tag without authorization. If blocked by missing private history, preserve HOLD_EXTERNAL and report exactly what was checked.

## Local tests (repository root)

- Numeric quickstart and actual stdio MCP: see [README.md](README.md), [SPEC-001](docs/specs/SPEC-001-ai-invocation.md).
- Current six spec suites: [SPEC verification](docs/specs/VERIFICATION.md). Node test files and JSON schema checker are separate; verify ordinary manifest hashes.
- Public current gate: python -B tools/v32_public_ci.py --evidence-dir verification/v32-public-ci (fresh isolated checkout with declared native dependencies). Strict historical audit: python -B tools/v32_release_gate.py generate --evidence-dir verification/v32-ci; exit 2 means HOLD, not success.
- Run declared local V3.3 I/O probe and independent reproductions as in [REPRODUCE.md](REPRODUCE.md).
- Design tests: python -B tests/test_design_systems_nodes.py; python -B tests/test_design_gate.py; supported static browser proof in [docs/design-gate-static-browser.md](docs/design-gate-static-browser.md). For the registered scope run python -B tools/design_gate.py check-projects --project . --require-browser.
- Browser: tests/test_browser_demo.py, tests/test_live_demo_acceptance.py --strict, tests/test_workspace_editor_browser.py, tests/test_workspace_parameters_browser.py, tests/test_lod_100k_browser.py; use existing local Chromium/Playwright. Emulator evidence is not physical-mobile evidence.
- Legacy full matrix: use pinned entrypoint manifest and independent exact commit, log all exit codes and internal skips, and record native prerequisite availability separately. Windows native C++ automation builder is explicitly unsupported by its documented Linux builder; do not mask it as PASS.

## Main file map

- docs/demo/live_runner.mjs, workspace_schema.mjs, workspace_editor.mjs: graph rules, persistent editor and safe sharing.
- docs/demo/lod_100k_canvas.mjs: tested synthetic visualization and actual registered graph are separate.
- nol.py / nol.mjs / nol-mcp.mjs: local invocation; src/cli/design_systems_nodes.py and data bundle: pinned design system runtime.
- tools/design_gate.py and related scanner/browser proof: scoped deterministic UI gate.
- docs/v33-historical-audit.md, .github/workflows/historical-audit.yml: unavailable historical proof boundary, never replace strict checks with public CI.
- [Operations and account/security](docs/ops-checklist.md), [reproduction](REPRODUCE.md), [historical archive](docs/archive/2027-01-02-a355e8b/INDEX.md).

No unauthorized public posts, new paid API spending, private data or credentials in source, evidence, logs or share links. Preserve intentional authorization boundaries and exact source history. If input or provenance is missing, do not guess.
