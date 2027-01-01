# Dynamic browser and workspace proof

This is a bounded offline browser replay of the reviewed NOL-EATER demo, not a universal design certification. The registered static fixture and the product are separate. The actual product remains HOLD; physical mobile evidence remains HOLD_EXTERNAL.

## Reproduction

- Python 3 and `python -m pip install playwright`, `python -m playwright install chromium` (or supported local Chromium).
- `python -B tests/test_design_gate_workspace.py` (11 cases).
- `python -B tests/test_design_dynamic_profile.py` (3 cases).
- `python -B tools/design_gate_workspace.py discover --project .` detects omitted plans, HTML/HTM/JSX/TSX/Vue/Svelte in the explicit workspace and reports HOLD when scopes are incomplete. The actual repository is expected to exit 1. No automatic global enforcement. Unregistered JS/CSS-only apps cannot reliably be discovered by this scan.
- `python -B tools/design_gate_workspace.py check --project .` requires every registered scope to pass independent strict browser replay, not caller-written receipts. The exact registry/scope/source/plan/audit/evidence bindings are rechecked after all replays. Generated VCS/dependency caches are excluded by name; dist/build are scanned. The exact known template and static fixture are not proof of a product. Run this as a mandatory release gate on the supplied workspace; a nonzero exit is not a success.
- `python -B tools/design_dynamic_replay.py --out reports/design-dynamic-proof-run --soak-seconds 60 --measure-only` gives scoped behavioral measurements, exit 0 only when the fixed scenarios pass. Omit `--measure-only` for strict release mode: exit 2 remains HOLD for unverified visual and physical-device behavior. It is not a replacement for `design_gate.py`.

The optional `check-new` CI mode checks every registered static project and fails for new omissions outside the explicitly fixed legacy-debt list; it reports `HOLD_KNOWN_PRODUCT_DEBT_NO_NEW_OMISSIONS`, with `product_release_status: HOLD`, not a product PASS. The full strict `check` remains red until product compliance is verified. The debt list is code-reviewed and must not be automatically expanded.

## Trust boundary

The fixed Python replay reads SHA-pinned reviewed assets from the explicit workspace; Playwright serves the in-memory exact bytes at a synthetic origin, only fixed GET paths without query strings, with service workers blocked and WebSockets closed. Tests use isolated public synthetic fixtures and no credentials. The route tests deliberately reject POST, arbitrary query, unpinned JS and external navigation. No caller JS, external URL, replay extension, or user input script is evaluated. The fixed browser probe measures selected real states only. New or changed JS/CSS is HOLD until independently reviewed. Prepare fresh candidate with `python -B tools/design_dynamic_reviewed_profile.py --reviewed-commit <full-reviewed-commit> --out <new-file.json>`; it verifies Git HEAD and raw committed source bytes and cannot overwrite the active profile. After independent review, a separate explicit activation must update the trusted profile and its constant pin together. Do not automatically repin modified assets.

## Actual base evidence

`reports/design-dynamic-proof/dynamic_replay.json`: 5 widths (390/768/800/1280/1440), 40 states. Live wire baseline PASS, injected contract failure localized, reset restored identical SHA at all five widths; LOD fixture 100K active; no unexpected external requests, page errors, document or navigation horizontal overflow. 1,698/1,698 checked opaque text samples AA, *1,445 unresolved*; every measured state includes targets below 24 CSS px, so product visual acceptance is HOLD. Graph control overlap/clipping remains visible in the 390px fault screenshot; document overflow alone cannot certify controls. 60.045 s mobile emulation, 264 loops, one restored run hash; heap delta +6,722,596 bytes, peak 11,139,224 bytes; DOM delta +1,794 nodes (no forced GC). This is a warning, not proof of absence of leaks. No extrapolation to installed/physical app or all states. Runtime LLM calls 0 for these fixed demo fixtures. Proof SHA-256 `2d43a943d6ac5bcd64a22c4b033157309f6091256a6550b865718637faf14f31`.

## Physical acceptance kit (HOLD_EXTERNAL)

On a real Android and/or iOS device, use only the reviewed public demo with no account or private graph. Record device model family, OS/browser version (no serial, account, IP, personal paths), CSS viewport and actual touch orientation. Replay initial/repair/run, keyboard/assistive focus, search/LOD, tap controls and scroll in both orientations. Measure target dimensions, visible overlap, touch response and real device screenshots. Repeat for 5–10 minutes and capture heap/battery/thermal indicators if supported, without estimating absent measurements. Keep screenshot hashes and explicit observed failures. An emulator does not satisfy this physical gate.
