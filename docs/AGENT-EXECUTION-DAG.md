# T13-F deterministic execution DAG

agent.execution_dag.v1 accepts a sealed normalized result from existing
agent.catalog_refresh_diff.v1, caller-supplied verified model capability/
availability attestations, explicit per-provider shared-quota concurrency
ceilings, tasks and one current receipt per task. No model names hardcoded.
No conversion of provider remaining percentage into imaginary task slots.
Fresh verified catalog, auth, route, overage disabled and nonempty positive
shared buckets are all required. Unknown or stale evidence is HOLD.
Each active task or new proposal reserves one unit per shared quota bucket
and one model slot in the local planning calculation. The caller MUST perform
atomic reservation/revalidation (including unrelated active jobs) before any
actual dispatch. No real provider dispatch is performed or authorized here.

Stable task IDs/source hashes, exact dependency edges and artifact hashes
define the graph. A dependent task cannot become ready until all upstream
receipts are verified completed and include matching artifact SHA. Active,
unknown or previously assigned receipts suppress duplicate proposals. A
failed task hands over only with verified no-turn, no spend, no external
effects, fresh receipt, remaining bounded attempts, and distinct provider.
Other failed tasks block descendants. Cycles/dangling deps yield global HOLD.
Each ready proposal has deterministic dispatch_key for an external idempotency
ledger. A SHA binds content, not external provenance: receipt attestations must
come from trusted host; caller-supplied hashes do not establish real execution.

Use src/tests/test_agent_execution_dag.py sample() for the exact synthetic
fixture, generated via the existing catalog node, and actual() for a fixed
stdlib-only subprocess test: two tasks genuinely overlap; C then starts
after A and B finish; artifacts independently checked. Testing does not
invoke any subscribed AI, use a network, read secrets, or run arbitrary
commands. Real remote multi-agent scheduling, cross-process atomic host
reservation, provider completion/spend attestation, and UI graph wiring are
not implemented by this pure decision node.
