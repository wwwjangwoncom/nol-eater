# agent.implementation_evidence_gate.v1

This pure advisory gate prevents a review/plan, unsupported/failed provider,
unapplied output or root-manual change from being labeled exact CLI
implementation. It consumes caller-supplied normalized catalog and sealed
execution DAG evidence, exact assignment with fresh quota group attestations,
a completed verified provider implementation receipt (actual model output
digest + emitted patch digest), applied diff and exact allowed relative file
paths/before-after SHA, and an independently verified passing test receipt
that binds the same diff and changed file hash list. Unknown, missing, stale,
mismatched, manual/review-only, failed, or drifted evidence is HOLD. Shared
quota capacity is not multiplied per model; no real quota reservation or
provider identity is authenticated merely by these hashes. No runtime LLM,
tool execution, actual dispatch or retry approval. On HOLD it points to
existing agent.execution_dag.v1 for advisory routing; actual retry still
requires the existing safe handover rules and trusted host reservation.
Root manual and review-only labels are explicit. Exact patch mismatch is
intentionally HOLD even if the CLI contributed useful code and human review
improved it. A caller must report the latter honestly as CLI contribution
plus reviewed changes, not exact untouched CLI implementation.

Actual official Codex session: model gpt-6.2-astra low, signed-in ChatGPT
subscription preflight (primary 100%, secondary 93%, no extra paid fallback
requested), one concrete module generation, observed 57.9505523s, input18526,
cached input11136, output2568, reasoning0. Provider output receipt
IMPLEMENTATION-GATE-CODEX-RECEIPT.json. The returned source was actually
applied with independently reviewed corrections: explicit manual reason,
platform path checks/case collisions, READY_BATCH and dispatch-key seal,
independent reviewer identity, and result-to-evidence binding. The reviewed
output is not misrepresented as an untouched model patch. Billing was not
independently observed. Tests are synthetic data, not evidence of real
automatic provider dispatch. Actual temporary isolated NOL registry tests
recorded in IMPLEMENTATION-GATE-REGISTRY-RECEIPTS.json; original entrypoint
restored byte-for-byte. Existing base d7c3312, main, 03b and grader unchanged.

Registry integration: add agent_implementation_evidence_gate.py SHA in
AUTOMATION_PINS; run with existing nol_start.py --input-file. Python path
only; JS/native parity not yet claimed.
