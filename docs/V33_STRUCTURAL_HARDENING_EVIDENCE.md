# Structural hardening evidence (2027-01-01)

Base `a355e8b`. Local synthetic tests only; no external service or real side-effect dispatch. Status DONE means verified at the specified local boundary, not universal security.

| Item | Status | Evidence |
|---|---|---|
| 15 | DONE | Fixed backend/architecture enums, interpreter/OS fields and presence-only audit flags; SHA-bound benchmark cache; unlisted secret values and alias canary not echoed. Existing durable transaction request digest unchanged. |
| 16 | DONE | Direct meter→centimeter mismatch rejected with no added edge; explicit converter executes 77 m → 7700 cm. Declaration is not physical correctness proof for arbitrary code. |
| 17 | DONE | Instrumented six-node DAG confirms only dirty node + downstream dependents evaluate; unrelated chain retained. |
| 18 | DONE | Two real local writer processes with same expected head: exactly one commit, other exit 7; stale writer rejected and completed effect stays HOLD on audit race. |
| 22 | DONE | Exact pinned grants, capabilities/policy rejection and fixed tool subprocess environment canary checks; no arbitrary plugin execution claimed. |
| 23 | DONE | Synthetic save failure and interrupted dispatch become UNKNOWN, replay never dispatches twice; completed reconciliation rejected. |
| 24 | DONE | 7 executable mutation subprocesses killed, 7 corresponding unchanged controls exit 0; mutated source compiles before execution. |

## Commands and observed outcomes
- `python -B tests/test_v33_hardening_structural.py` 10/10, seven mutants each exit 1 vs baseline exit 0: restart, request-conflict, env-bound-cache, env-fingerprint-backend, audit-expected-head, dirty-closure, plugin-exact-grants.
- `node --test tests/test_hardening_units.mjs` 1/1.
- `python -B -m unittest src.tests.test_plugin_cluster.PluginTest.test_privilege_deny_fixture_and_minimal_env -v` 1/1.
- Direct scripts: `python -B tests/test_v31_durable_transaction.py` 9/9; `python -B tests/test_v31_provenance_audit_transaction.py` 14/14; `python -B tests/test_v32_graph_index.py` 5/5; `python -B tests/test_v3_audit_fixes.py` 12/12.

Claude Sonnet 5.5 high subscription performed design and native test/code edits; Codex GPT-6.2 Astra attempted but local runtime provisioning/approval failed, no source output. AGY Gemini Neon High independent advisory request timed out with zero reported tokens; no claimed review. Final independent modifications and execution handled locally. No API key or new charge authorized; model list-price figures do not prove billed cost. Real external effects/providers are HOLD_EXTERNAL, intentionally outside safe test scope.
## Runtime boundary follow-up
- V3 `Graph.execute`: environment SHA retained on successful commit, changed environment causes full reevaluation before reuse. An environment change during evaluation prevents publication. `snapshot` / `replay` output includes execution environment metadata without changing snapshot identity or durable request IDs. Test simulates an environment fingerprint transition (no unverified external backend invocation), confirms independent output unchanged and all three nodes reevaluated. Legacy snapshot persisted data does not attest the original environment.
- V3 benchmark disk cache: independent bounded process-local anchor is required. A correctly self-sealed but forged on-disk value is reexecuted; unanchored disk after process restart is also reexecuted. Same-process unchanged record skips execution. This is not persistent authenticated storage; V2 legacy disk/graph cache retains old contract and is HOLD for hostile-disk security, V3 LLM replay external provenance HOLD. No universal performance claim.
- Plugin execution grants are tested at actual runtime host boundary: revoked, subset or duplicated grants raise before `subprocess.run` (spy confirms zero calls); valid fixture starts two fixed local tools with explicit scrubbed env. No OS isolation for hostile native code is asserted.
- Follow-up 12/12 structural Python tests, 5/5 graph-index and 12/12 prior audit fixes; 7/7 mutation kills still pass. Runtime plugin test PASS.

Independent Astra review follow-up: 14/14 structural tests, 5/5 graph index. Both CAS writers reach an explicit barrier before commit; all seven syntax-valid mutations fail via exact semantic marker, unchanged controls exit zero. Environment includes allowlisted platform system and interpreter implementation; escaped Windows path canary absent. Replay receipt explicitly counts reused unknown-origin nodes and executed values depending on unknown restored inputs, not authenticated provenance. Legacy selective replay and V2 cross-process behavior unchanged and generic provenance remains HOLD. No credential or raw provider output stored.

V2 runtime cache environment follow-up: Project run/bench, graph runtime and MCP now bind versioned environment SHA to cache records or keys. Legacy envless disk cache cold-invalidates once; same-environment cross-process reuse remains. Actual Python-to-JS backend change cold-recomputes and returns identical result values/SHA; MCP within one session false/true/false/true and output content parity excluding cache metadata. New test `python -B tests/test_v2_cache_environment.py` 3/3. Unchanged legacy functions p1,p2,p3,p4,p6 in tests/v2_verify.py ran with actual Python/JS (5/5 each), including 1000/1000 warm and 998/999 affected-only hits. Full 4-backend historical suite not rerun here: native binaries unavailable in linked worktree. GPT-6.3 Astra source-only review found no demonstrated change to result SHA; raised empty-graph migration conditional (input validation explicitly rejects zero nodes), and noted intentional added receipt metadata differs across backends. V2 disk self-seal is integrity, not authentication against same-user resealing; hostile-disk authenticity remains HOLD. No new credentials stored.
