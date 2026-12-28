# Agent assignment coverage (advisory)

This node reuses three exact pinned existing Python modules: execution DAG,
official CLI role router, and implementation evidence gate. It reports observed
assignment coverage, not a provider process monitor. Dynamic catalog presence
never equals active use. A model without a verified current receipt is
idle_unobserved (not verified operational idle). Assigned is reserved, not
executed; running/completed verified receipts are attempted execution, failed
dispatch without a verified model turn is not credited, prior completed artifact
does not by itself prove applied code. Applied credit requires the actual
existing implementation evidence gate and a matching verified completed
task/provider/model/source receipt. Duplicates are rejected fail-closed.
Root/manual/review-only gate evidence is never credited as implementation.

Role route inputs use seconds clock aligned to DAG milliseconds, fresh evidence
within 300 seconds, explicit capabilities and cost authorization. Non-CLI
routes are suppressed, not forced to use an idle model. Existing DAG enforces
dependencies, verified receipt hashes, unknown quota/cost HOLD, per-model slot
and shared-bucket capacity. A planning copy narrows allowed provider IDs for
fresh undispatched tasks only; original graph nodes, source, dependency edges
and historical receipts are unmodified. Diversity-first optional plan caps
model slots without changing shared groups and is accepted only if it preserves
ready count and increases distinct model proposals. A proposal does not reserve
actual external capacity, execute, authorize retry or spend; caller must
revalidate and atomically reserve before real dispatch. No runtime model calls.

Actual official Antigravity Gemini Helium Medium source and test generation
receipt included: SUCCESS, 69.7687551 sec, one turn, input14053/output16390
(thinking4991), total30443, extra credit disabled; independent billing not
observed. Generated source/test were actually applied with compatibility and
safety review corrections: exact sibling pin typo, actual existing DAG id and
tuple return, actual eligible router alternative fields and seconds clock,
receipt state/credit checks, duplicate evidence, filtered task status, and
exact fixture shapes. The model contribution is real, not a claim of an
untouched patch; exact provider response and final code hashes are distinct.
6 test groups and actual temporarily registered Python CLI PASS; original
entrypoint restored byte-for-byte. JS/native parity not claimed.
