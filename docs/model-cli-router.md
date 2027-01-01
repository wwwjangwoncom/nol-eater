# Official subscription CLI host execution preview

This host-only module extends existing deterministic `agent.cli_route.v1` and
`agent.cli_probe.v1`. It must not be exposed as an untrusted MCP tool that can
create approvals. `run_routed_jobs(cases, providers=..., receipts=...,
consume_receipt=...)` requires a trusted host's exact job SHA-256, verified
subscription/auth, reserved quota and verified no-overage configuration, expiry
within 300s, pinned executable and allowlisted independent workspace. A mandatory
atomic host callback validates and consumes each receipt once; absent host
integration always HOLD. Plain incoming JSON can never mint that callback.
No paid API fallback; no automatic retry where a provider may have consumed quota.

Eligible independent native jobs use up to four concurrent CLI subprocesses.
Same checkout is not independent and does not run concurrently. A route to a
verified NOL node or direct Dot returns a distinct handoff with no extra model
call. A route mismatch or missing evidence HOLDs. The host must honor handoffs
rather than claiming they were executed by this helper.

Implemented real native Codex invocation uses fixed `exec --sandbox read-only
--ephemeral --ignore-user-config --json --cd <approved workspace> -`; prompt via
stdin; bounded approved task and timeout; no shell, no API credential env
overrides, no arbitrary CLI flags. The tool's output is private to the trusted
host; do not publish events or log raw prompts. Successful exit plus structured
turn.completed verifies CLI turn completion, not correctness of its content.
This is read-only dispatch, not a write/commit/deploy authorization. External
network action remains prohibited unless separately approved and supported.

Claude Code, Antigravity, Gemini require provider-specific verified official
safety/auth/quota contracts before activation; they are not executable here.
Cloud actual no-model read-only probes: Codex CLI 0.172.0-alpha.2,
ChatGPT login status true, required safety flags present. Existing
agent_cli_probe_local.py --read-codex-quota returned zero quota buckets in
8.041 s (no model calls). Claude/agy/Gemini binaries absent. Therefore no
evidence of available quota or no-overage and **no live provider dispatch**.
No model credential or usage bypass.

Tests: test_model_cli_router.py deterministic injected mock subprocess and
a 2-party thread barrier verify concurrent execution code path and exact args,
one-time receipt, stale/malformed/hash/no-overage/approval gates and route
handoffs. This is simulated transport, not a live model test. Existing pure
selector/probe tests rerun. Real Codex help/version/login-status and read-only
quota probe actually executed; no model calls. No GUI or MCP host bridge
publication, no billing or settings changes, no new external API spending.

## Independent review hardening

The default real subprocess collector now bounds the combined stdout/stderr
while reading pipes; overflow terminates the process and returns an
indeterminate non-retry result. Actual harmless Python child processes tested
both single-stream and combined-stream overflow, valid stdin/output, and timeout.
On POSIX an isolated process group is terminated; on Windows the direct CLI
process is terminated, without promising control of unrelated descendants.
The collector also bounds read-only version/login/help probes. Injected test
transports are host-trusted and remain separately checked.

Raw CLI events are absent from the normal returned result; an explicitly
provided trusted-host private_sink callback can consume them independently.
Only the output SHA and status are forwarded by default. Sink failure is
indeterminate and must not trigger retry.

All workspace and executable path components are checked with lstat; symlinks
and Windows reparse points are rejected, and directory identity is rechecked
after approval/probe and directly before launch. Nested workspaces are not
independent. Host Provider must explicitly attest exclusive path control;
otherwise HOLD. These are layered checks, not a fully atomic cross-platform
path-open/exec primitive: host must ensure no attacker can mutate approved
path components during dispatch, particularly on Windows. This remains
unverified on a real Windows filesystem. No live provider task was invoked.
Both direct module and package import paths are regression tested.

## B21 live model eligibility and checkpointed safe fallback

`python -B tools/agent_cli_probe_local.py --model-roster` is an explicitly
requested metadata-only discovery operation. Fixed CLI commands query version,
login/auth status, official Codex app-server model/list and account/rateLimits/read,
and AGY models and usage. No inference, token extraction, login change or paid
fallback. Claude's direct CLI help aliases are not live account model evidence:
its model list remains empty rather than guessing. Shared quota windows are
reported as shared, not an individual model's quota. A fresh list is not
authorization, guaranteed availability, or evidence of no-overage.

The existing host-only router accepts an optional exact model ID. It requires
a current trusted `nol.live-model-roster.v1` snapshot with verified provider
auth, exact listed model, positive fresh 5h/weekly quota windows plus the existing
model/job-bound zero-cost approval, reserved quota, no-overage evidence and
atomic receipt consumption. The only currently supported execution contract
remains safe read-only Codex. Unsupported provider launch is HOLD; no new
Claude/Antigravity execution adapters or model API charge are enabled.

`run_checkpointed_model_job` takes trusted host callbacks to refresh metadata
and issue a fresh exact receipt per attempt. It tries another candidate only
after an authoritative pre-launch HOLD with zero dispatched model calls.
Timeout, output truncation, missing completion, private sink failure, crash
after IN_FLIGHT or any uncertain outcome is never retried automatically.
Checkpoint creation is exclusively locked and atomically replaced/fsynced in a
host-controlled directory. Contents include request/attempt hashes, state and
sanitized result fields, never raw prompts or output. A digest catches accidental
corruption but is not authenticity against malicious host modifications.
Existing lock/in-flight/indeterminate/mismatched checkpoint HOLDs; completed
matching checkpoint is returned without execution. Operator reconciliation
is required before a new approved run. No automatic stale lock removal.

Offline tests: `python -B src/tests/test_model_cli_checkpoint.py` and
`python -B src/tests/test_model_cli_router.py`. Injected transport proves
launch and no-retry decisions without actual model invocation. Explicit live
metadata check is separate and never enables a dispatch by itself.

### Independent review hardening
`--model-roster` discovers metadata only; PATH-based discovery and provider-shared/group quota snapshots are advisory, not dispatch authorization. New explicit-model jobs require a trusted host model-specific quota scope (`host_verified_model_specific`) and exact provider executable SHA plus opaque account-binding SHA configured in `Provider`. Host attests that account identity and actual reservation through its authentication integration; this tool does not infer either from CLI status. The receipt must bind the exact provider/model/account/executable/quota windows via `model_quota_binding`; successful atomic receipt consumption remains mandatory. Unknown/shared quota or unbound provider evidence is HOLD, even if CLI discovery reports 100%. Per-provider observation age and receipt expiry are rechecked immediately before launch. Current subscription CLIs do not expose model-specific quota reservations through the metadata commands; live explicit-model dispatch therefore remains HOLD without host integration. Offline transport tests are synthetic; they do not establish live billing safety.

### Windows Codex workspace-write operator workflow (verified 2027-01-02)
For an explicitly authorized isolated worktree, the installed official native Codex executable can accept `exec --approve-for-me --ignore-user-config --ephemeral --skip-git-repo-check --model <verified-model> --json -`. `--approve-for-me` itself selects the workspace-write sandbox and automatic approval reviewer; do not combine it with explicit `--sandbox workspace-write` (the installed CLI refused that combination). Scope `TEMP`/`TMP` to the authorized scratch directory for that process only. Do not change global permissions, disable the sandbox, elevate OS privileges, export credentials, or silently enable write access in the deterministic host router.
Verified on the authenticated subscription `gpt-6.3-astra`: normal noninteractive `-a on-request` workspace-write returned `approval request failed`, and the sentinel was absent; official direct `codex sandbox --permission-profile :workspace` returned `windows sandbox failed: app runtime provisioning service is unavailable; refusing helper fallback`. The separate official auto-review `exec --approve-for-me` path exited 0 and created a scratch sentinel; independent host readback matched exact content. That is scoped evidence, not universal permission or billing authorization. Before every new authorized write task, verify a harmless sentinel and actual resulting diff; do not infer success merely from model output or exit code. If the official reviewer refuses or a human approval is needed, stop that path and surface the exact decision; never bypass the sandbox.
