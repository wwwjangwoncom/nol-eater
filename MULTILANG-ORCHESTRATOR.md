# NOL multi-language orchestration (public-safe local preview)

`dev.multilang.orchestrate.v1` creates four deterministic independent work slots: Python, JavaScript, Rust and C++. Each has an isolated temporary output scope and a proposed isolated worktree label for future implementation. The existing `agent.cli_route.v1` result is accepted only after its canonical hash and no-external-action/no-model counters validate. Missing evidence yields HOLD/plan-only; no fabricated model results.

```sh
python3 nol.py run dev.multilang.orchestrate.v1 --input "$(cat fixtures/multilang/plan.json)"
python3 nol.py run dev.multilang.orchestrate.v1 --input "$(cat fixtures/multilang/execute-fixtures.json)"
python3 src/tests/test_dev_multilang_orchestrate.py
```

The execution mode requires explicit local read, temporary local write and subprocess permissions and max additional cost zero. Actual fixed fixture jobs start in four independent temporary folders via a thread barrier; within each, Python CLI and native JS CLI run two pinned demo nodes; Rust and C++ compile existing pinned native backend source in the temporary slot and execute two fixed binary64 fixtures. No caller-provided executable, prompt, shell syntax, output destination, path, network or credential inputs. Python/JS use local NOL CLI; C++ uses fixed g++/clang++ or Windows `cl.exe` if available; Rust uses `rustc`. An authorized user may initialize an existing trusted Visual Studio Developer Shell before invoking the Python command; the node cannot execute setup scripts or install tools. Missing compilers return explicit `unsupported_tool_missing`, failed jobs block the global result. Source pins and locked grader verified before/after; no main or repo output modification. Reports include real process start/end, actual overlapping subprocess peak, per-fixture SHA, elapsed, deterministic plan/result semantics (not variable timings), and cleanup. Temporary source outputs are not production implementation.

`cli_dispatch_plan` is explicitly opt-in, requires implementation profile, verified canonical advisory official-provider routing result and permission, and emits allowlisted command **prefixes only** (Codex/Claude/Antigravity/Gemini). It does not invoke those processes, fabricate agent coding, assume authentication/quota, or run a real implementation prompt. Before actual CLI code generation the external orchestrator must independently verify current provider installation, approved scope/zero additional spend/auth and sandbox permissions; the node has no such authorization. No shell, arbitrary arguments, downloads or API usage. Each implementation worktree must be independently staged, tested and reviewed before potential merge, separately authorized.

Public T10 frozen baseline `0bedaf48d93a930d0009c0b54d308a21172de392`; grader raw SHA256 `16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208`. Existing pure automated baseline suite remains separate (`./check.sh`) and requires no compiled backend. Test fixtures are synthetic. Cloud observation: Python/JS/C++ pass, Rust compiler missing; never claim all four parallel jobs passed in cloud. Notebook may run the same source pack with the preinstalled Rust and an existing MSVC Developer Shell; actual result requires observation.

## Forward extension: actual 13-node gate fixture mode

```sh
python3 nol.py run dev.multilang.orchestrate.v1 --input "$(cat fixtures/multilang/execute-automation-fixtures.json)"
```

This explicit permission-gated `automation_fixture_execute` mode launches four independent temporary runtime slots concurrently (Python, native JS, native Rust, native C++), each evaluating the same 13 fixed **synthetic** gate fixtures (11 original automation contracts, Notion room poll, approved promo idea). Inputs and expected result SHA-256 are pinned; each runtime is called through its actual registered CLI/backend, not Python calculation fallback. The runner verifies result type, exact backend, zero runtime LLM calls, expected semantic hash and independently canonical value hash (the declared deal radius/distance JSON binary64 representation is normalized for JavaScript's integral-number wire formatting). No arbitrary user path, prompt, executable or external API.

Native binaries must already have been built with the independently pinned source/binary manifests. Missing compiler/binary manifests or unsupported nodes are HOLD; no dependency installs, hidden model calls or fallback. `all_four_pass` is returned only if every slot actually passes all 13. Process intervals and measured concurrent overlap are emitted separately from the deterministic semantic hash; an unsupported subprocess may overlap while returning HOLD, so overlap alone is not successful four-language execution.
