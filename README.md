# NOL-EATER

**Let AI click once too.** Build once, verify once, reuse deterministic work.

**Open a trusted local project from this clone:**

```sh
python -B nol.py ide . --allow-shell
```

![Actual local IDE workflow (captured on Windows)](docs/ide-v1-demo.gif)

The explicit shell option allows commands to run locally; omit it for editing without shell execution. Measured launch on the audited Windows fixture: 2.084 s. The 15-second excerpt uses actual browser footage at original speed, with cuts between steps and privacy masks over local paths and synthetic receipt identifiers; it is not a simulated UI.

NOL-EATER's focus is different from a conventional VS Code or Cursor workflow:

- **Verify once, reuse a locked operation:** one explicitly approved subscribed AI call selected an existing synthetic mailbox node; its verified replay reproduced the same SHA-256 with zero runtime LLM calls. Not arbitrary generated code execution. Billing was owner-attested, not machine verified.
- **See a concrete design defect and repair it:** the scoped static preview reports measured contrast failure and the actual CSS source line; a saved repair is independently rechecked. It does not certify arbitrary websites.
- **Recompute only the affected dependency path:** the tested three-file fixture reran its changed leaf and consumer, reused the untouched independent node, and matched a cold result.

Local editor capabilities include an offline CodeMirror bundle, Git, and opt-in terminal execution. Language analysis is bounded (Python AST and safe formatting; partial JS/TS/Rust/HTML/CSS); it is not full LSP parity. The IDE browser proof measured 80 actual states across five emulated viewports and two themes, with 3,046 contrast samples and zero observed failures. Physical mobile devices, unmeasured states and full-product certification remain HOLD.

NOL-EATER connects versioned local nodes and their contracts into a graph. One node performs one role; reusable graph references preserve constituent identities and addresses. The CLI and stdio MCP provide deterministic execution and SHA-256 receipts. The browser demo explores editing, replay and LOD visualization.

**Current scope and limitations:** [STATUS.md](STATUS.md) is the single verification status register. A scoped green CI or static design proof is not a full-product release certification. Actual full NOL UI design certification is HOLD.

## Quickstart

From a clone of this repository (Python 3 or Node.js, no API key):

    git clone https://github.com/wwwjangwoncom/nol-eater.git
    cd nol-eater
    python -B nol.py run demo.add_one.v1 --input '{"version":"1.0.0","value":41}'
    node nol.mjs run demo.add_one.v1 --input '{"version":"1.0.0","value":41}'

Both paths return numeric value 42, extra_llm_calls 0 and stable result SHA-256 73475cb40a568e8da8a045ced110137e159f890ac4da883b6b17dc651b3a8049 in the audited fixture. Timing and backend metadata are contextual, not part of that result hash.

    python -B nol.py list --automation
    python -B nol.py inspect design.token_lookup.v1

For local failure recovery, install the declared V3 dependencies (see [REPRODUCE.md](REPRODUCE.md)), then run:

    python -B tools/v33_io_probe.py

It uses synthetic loopback HTTP and temporary-file faults, not production services. See the measured evidence and HOLD cases in [STATUS.md](STATUS.md) rather than inferring universal savings or universal recovery.

## Design system nodes and project gate

The offline design nodes cover six public design-system reference bundles: Apple HIG, Material 3, Fluent 2, IBM Carbon, Atlassian and Ant Design. [Node contracts and examples](docs/design-systems-nodes.md) and [license/provenance boundary](docs/design-systems-third-party.md).

A project chooses a single base design system, records source/token/evidence contracts, and checks the deterministic audit. [Scoped gate](docs/design-gate.md); [trusted browser replay for supported static HTML/CSS](docs/design-gate-static-browser.md). The static example is not certification of the full dynamic NOL application.

    python -B tests/test_design_systems_nodes.py
    python -B tools/design_gate.py check --project examples/design-gate-static-demo --require-browser

The strict check requires an available local browser and Playwright; unsupported assets or missing dependencies are HOLD.

## Local stdio MCP

Configure your MCP client to start Node.js with the absolute path to nol-mcp.mjs and the repository as its working directory. The registered interface includes nol_list, nol_inspect, nol_run and scoped nol_run_batch. See [SPEC-001](docs/specs/SPEC-001-ai-invocation.md) and its [current and historical verification](docs/specs/VERIFICATION.md). No remote service, account or unrestricted host capability is implied.

## Browser demo and documentation

- [Published landing](https://wwwjangwoncom.github.io/nol-eater/) and [interactive demo](https://wwwjangwoncom.github.io/nol-eater/demo/) (production deployment evidence is separate from local tests).
- [Guide source](docs/guide/index.html), [demo implementation](docs/demo/README.md), [node hub source](docs/hub/index.html), [replay source](docs/replay/index.html).
- [Technical reproduction](REPRODUCE.md), [operations checklist](docs/ops-checklist.md), [collaborator handoff](HANDOFF.md).
- [Historical V3.2 measured results](docs/benchmarks/v32/README.md) and [historical A/B briefing fixture](docs/benchmarks/t12-ab/README.md); different workloads and scopes are not interchangeable.
- [Current verification status](STATUS.md); [historical documentation archive](docs/archive/2027-01-02-a355e8b/INDEX.md).

## License

See [LICENSE](LICENSE) and [third-party design-system provenance/licensing](docs/design-systems-third-party.md). No claim that every third-party system, logo or asset may be redistributed.
