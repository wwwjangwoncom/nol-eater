# HANDOFF — live NOL-EATER demo

## V3.3 hardening workflow

Start from the exact public baseline `94d3d510599e05e7284f246d32aab0e5eca494cc` or the explicitly authorized candidate branch. Preserve the grading/03b contracts and historical audit. For the synthetic local I/O fault harness use `python -B tools/v33_io_probe.py` after declared dependencies; see [REPRODUCE.md](REPRODUCE.md). Review actual GitHub Actions checks for each of the three OS jobs. Never treat an unavailable historical ref, unverified human action, or skipped OS as a PASS. No community publication, account changes, main merge, or tag modification without separate authorization.

## V3.2 integration
Run `python -B tools/v32_public_ci.py --evidence-dir verification/v32-public-ci` in a fresh public candidate checkout with the required native dependencies. This verifies only current runner-supported public gates. For the original strict audit, use `python -B tools/v32_release_gate.py generate --evidence-dir verification/v32-ci`; exit 2 remains HOLD. Do not publish missing private history or treat public CI as historical certification.

Use a fresh clone with exact stored bytes (`.gitattributes`). Read [serial reproducibility report](docs/benchmarks/v32/README.md) and use `tools/v32_release_gate.py` for current candidate, not the immutable old phase-gates as a claim of historical success. `build_geometry_native.py` builds the independently authored numeric Rust profile, with explicit JS fallback for unsupported graphs. Keep original 03b and grader unchanged.


## Start here
- Repository: https://github.com/wwwjangwoncom/nol-eater
- Live: https://wwwjangwoncom.github.io/nol-eater/
- Demo: https://wwwjangwoncom.github.io/nol-eater/demo/
- Baseline: 18e761dc1df98b331c65172722dc6981d5c80acc. Work on a fresh branch from the actual current main; never overwrite unrelated work or old tags.
- Read the top of STATUS.md and docs/demo/README.md. One node = one role. Supernode = immutable versioned graph reference, never flatten or duplicate internal nodes. Connections are actual graph relationships; incomplete chain must never be PASS.

## Main files
- docs/demo/live_runner.mjs — deterministic graph evaluator, explicit ports, stable result SHA, trace/receipt, cache, node catalog, DOM wire editor.
- docs/demo/workspace_schema.mjs — portable workspace/graph reference validation, graph schema and safe sharing.
- docs/demo/workspace_editor.mjs — workspace UI, local persistence, undo/redo, graph refs, params, camera.
- docs/demo/lod_100k_canvas.mjs + lod-ux.css — 100K synthetic scale fixture and actual 135-node data layer; empty view recovery, navigation.
- docs/demo/demo_v2.mjs/index.html/demo.css — browser integration, localization, onboarding.
- tests/test_live_demo_acceptance.py — independent real Chromium acceptance; tests/live_demo_baseline_18e761d.json — preserved baseline evidence.
- docs/benchmarks/lod-p2 — raw before/after measurement, limitations.

## Validation (from repository root)
```bash
node docs/demo/test_live_runner_engine.mjs
node tests/test_workspace_schema.mjs
python tests/test_workspace_editor_browser.py
python tests/test_workspace_parameters_browser.py
python tests/test_lod_100k_browser.py
python tests/test_live_demo_acceptance.py --repo . --strict --out ./demo-acceptance-evidence
node tests/test_demo_v2_gate.mjs
node tests/test_demo_v3_phases_2_7.mjs
node tests/test_mega_frontend_all_viewports.mjs
```
Browser test launchers require a local Chromium/Chrome and in some cases Python Playwright. Use the installed browser, do not casually download a new dependency. Test fresh profile desktop and emulated mobile; inspect exact result hashes and failure cases, not generic PASS banners. The historical toy harnesses are obsolete, explicitly not counted.
- Protected grader Git blob SHA-256: 16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208. No change to the grader, NOL_TASK or tag v1.0/v2.0; original dirty selfhost not touched.
- Publish existing Pages source main:/docs only after non-force fast-forward and live confirmation; if integration/regression fails do not falsely report a deployment. Roll back with ordinary reviewed revert, never force-push/rewrite history.
- No user credentials, private project data, or cloud API credentials in demo/share, Git or backup. Store source/test evidence in existing private Drive backups and verify raw bytes/hash/readback.
