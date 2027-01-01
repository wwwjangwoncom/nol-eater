# Minimal audited static demo

These are genuine Chromium-rendered mobile (375x900) and desktop (1440x900) PNGs from the listed HTML/CSS, using the IBM Carbon token values. They are ordinary reference images, **not** trusted browser proof. Strict check independently reopens every listed HTML via an in-memory route and measures actual DOM at 390/768/800/1280/1440 px in light/dark modes.

From repository root:
```sh
python -B tools/design_gate.py audit --project examples/design-gate-static-demo --require-browser
python -B tools/design_gate.py check --project examples/design-gate-static-demo --require-browser
```

Python Playwright and an already installed supported Chromium/Chrome are required. No auto-install, network navigation, or project scripts. A missing browser, dynamic/native source, unsupported visual feature or failing computed contrast/target/focus/overflow produces nonzero HOLD. This is scoped static HTML/CSS verification, not full WCAG certification. Generated audit JSON must be regenerated after source or gate changes.
