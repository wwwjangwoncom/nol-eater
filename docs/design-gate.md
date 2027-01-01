# Opt-in deterministic design gate

Choose exactly one official base system; the gate never silently mixes systems. Copy the `examples/design-gate-template` into your project, replace the declared observations and add **actual** PNGs at the two named viewport widths (CSS pixels, device scale factor 1). A template with no screenshots is intentionally HOLD, not a valid audit.

```sh
python -B tools/design_gate.py plan --project examples/design-gate-template
python -B tools/design_gate.py audit --project <project>
python -B tools/design_gate.py check --project <project>
python -B tools/design_gate.py check-projects --project . --require-browser
```

`audit` writes a source-bound `design_audit.json` only when current checks pass; `check` independently recomputes **all** results, validates actual NOL design nodes and exact manifest/file SHA, and compares the complete canonical receipt. No user-provided PASS flag, source hash, manifest pin or old receipt can override a failed check. Update the plan and regenerate after changing the source, screenshots, base, token catalog or policy. `sourceFiles` is an explicit scope, not a whole-repository claim.

Palette, spacing, radius, size and typography within scoped CSS must use named `--nol-color-*`, `--nol-spacing-*`, `--nol-radius-*`, `--nol-size-*` (verified size entries of spacing), and `--nol-typography-*` variables whose declarations match actual NOL token lookup receipts. Optional `aliases` maps `--nol-shell-*` to one approved token; define it as `var(--nol-...)`. Zero and a small set of semantic keywords are allowed; arbitrary nonzero style literals, foreign namespaces, unknown vars and computed/unresolvable scoped colors result in HOLD. Contrast pairs are derived from scoped CSS as well as declared observations. Potential inheritance is conservative; unknown dynamic CSS is not verified. Numeric typography values such as line-height ratios are canonicalized from verified token values; CSS property roles prevent size tokens substituting for typography. Breakpoint checks use actual `design.responsive_audit.v1` and require PASS, not INFO-only. Some systems have no pinned numerical rules for every requested category and correctly remain HOLD.

**PASS_SCOPED does not mean live browser accessibility certification.** The receipt explicitly records browser certification HOLD_UNVERIFIED. All relevant source file types under `sourceRoots` (default project root) must exactly match `sourceFiles`; only named generated directories are excluded and reported. Linked assets outside scope, dynamic/inline styles and unsupported visual effects block the static gate. Screenshots are hashed, dimensions matched to declared viewports and preserved as evidence. They do not prove the declared UI flags; independently inspect a real browser for visual interactions, layout and WCAG coverage. The gate has no network, no runtime model and no universal enforcement of projects outside its scope.

To enforce on a real project, add its repository-relative directory to `design_gate_projects.json` only when complete. The separate CI workflow runs deterministic regression and checks all registered projects; no registered projects reports `NO_PROJECT_REGISTERED` with nonzero CLI exit; CI only runs tests in that case, not product PASS. Missing registry or registered receipts fail closed. Existing CI remains unchanged. For local enforcement, append `python -B tools/design_gate.py check-projects --project . --require-browser` to the existing pre-commit hook or invoke the supplied sample `tools/hooks/design-gate-pre-commit`; installation is opt-in and never overwrites hooks.

Tests: `python -B tests/test_design_gate.py`. Test PNGs are deterministic synthetic structural fixtures only, not actual screenshots.

Full release: python -B tools/design_gate.py check --project <project> --require-browser exits nonzero until independent browser replay certification exists. The trusted fixed-code static browser replay can independently certify its supported static registered scope. Dynamic or unmeasured product surfaces remain HOLD even if static PASS_SCOPED. See docs/design-gate-static-browser.md and docs/design-dynamic-proof.md.

## Integrated product status

The registered static example is replayed with the trusted browser proof on each strict CI check. It is not the actual NOL application. The full NOL UI has a separate root design_plan.json and a HOLD audit receipt: the strict gate rejects external or dynamic assets. Unmeasured surfaces and unsupported UI remain blocked from full-release certification. See reports/design-dogfood/README.md and docs/design-gate-static-browser.md.
