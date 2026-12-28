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
