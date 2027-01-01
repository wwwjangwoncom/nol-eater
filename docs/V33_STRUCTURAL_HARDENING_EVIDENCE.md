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