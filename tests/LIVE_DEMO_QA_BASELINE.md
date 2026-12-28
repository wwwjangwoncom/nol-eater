# Browser QA baseline — 18e761dc1df98b331c65172722dc6981d5c80acc

This is an isolated public v2 baseline, not a release or production test. All browser runs used local loopback HTTP and headless Chromium; mobile was emulated.

- Existing phase2–7 gate: PASS, zero console errors/external requests. It did not observe the five correctness regressions covered by test_live_demo_acceptance.py.
- Existing test_demo_v2_gate.mjs initially timed out at demoV2Ready (server served docs/demo rather than docs, so ../i18n.mjs could not be resolved). Harness repair changes ONLY the served root to docs and navigation URL to demo/index.html. All checks/assertions untouched.
- Repaired v2 gate baseline: PASS desktop 1920x1080 and emulated mobile 390x844. In each viewport 5 views (135/24/2/11/25 members) returned zero label collisions, clipping, overflow, console errors and external requests. Model SHA b0ae74f9785d7e32ef926adabab4bdbc375d935dabf15edf1fbc02c7e7446e44 on both.
- Evidence screenshots: desktop SHA-256 cc4946b78d772e8465fb0af82b7ab611c3b9d62d1bcfdb62cf792706bcab36e5 (698029 B), mobile SHA-256 e26ba8af5ec8de67cc813b93f2036f979bccc3a62e78bfcfdc94e664a00f3ff4 (240339 B).
- Historical toy demo scripts left unmodified, not reported PASS: node tests/test-browser-headless.mjs failed exit 1 waiting for obsolete #run; python tests/test_browser_demo.py failed exit 1 waiting for visible #run (30s). Both target a superseded #operation/#value/#run UI and old fixture registry. The exact base has no #operation in tracked HTML, and #run occurs only in src/ui/workflow.html. These tests need a separately preserved historical fixture to be meaningful; not used as evidence of current live graph correctness.
- New independent acceptance baseline raw results: tests/live_demo_baseline_18e761d.json. Five correctness defects reproduced plus unsupported reusable grouping. Never fold the historical toy scripts into a false green count.


