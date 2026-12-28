# CLI telemetry preflight (advisory)
`python3 tools/agent_cli_probe_local.py` checks PATH discovery, fixed --version and documented login status commands. Output contains no path, account name, email, raw authentication output or secret. It uses no model task and reports measured per-provider and total elapsed times separately from decision hashes. `--read-codex-quota` additionally sends only documented read-only Codex app-server initialize/initialized/account/rateLimits/read requests. No login, account switching, reset, purchase, model or task dispatch is performed. This optional switch may contact the provider for metadata. Unknown results remain null.

The executable must be an already installed trusted vendor binary. PATH discovery alone does not attest authenticity. Windows command/batch wrappers are skipped rather than invoked using a shell. Installation does not establish authorization, model coverage, sufficient quota, or zero incremental cost. These fields remain unknown without separate verified evidence. A caller supplies only verified sanitized facts and explicitly required quota buckets/thresholds; expired or missing quota windows cannot authorize selection.

Official docs:
- Codex login status: https://developers.openai.com/codex/cli/reference/ ; rate limits: https://developers.openai.com/codex/app-server/
- Claude auth status: https://code.claude.com/docs/en/cli-reference ; usage is interactive, not scraped.
- Antigravity login status: https://antigravity.google/docs/install/ ; documented shell quota: https://antigravity.google/docs/cli/commands/usage/ . JSON response schema was not verified live here; automatic usage extraction deferred, not fabricated.
- Gemini CLI /stats model: https://geminicli.com/docs/resources/quota-and-pricing/ ; no fixed standalone auth/usage command verified.

After pinning the module in the automation registry:
```sh
python3 ./nol.py run agent.cli_probe.v1 --input "$(cat fixtures/cli_probe/synthetic.json)"
```
The fixture is synthetic. Output `providers[*].route_candidate` matches agent.cli_route.v1 CLI input; only the selector evaluates policy, permissions, costs and status. Actual task timing/model calls are distinct and unmeasured until a task actually runs.


## Actual official subscription response parsing

`--read-agy-quota` optionally invokes the fixed read-only `agy usage --json`
command when the executable is available. Parent notebook observed SUCCESS,
zero usage tokens, Gemini weekly/5h remaining fractions 1/1, third-party
weekly 0, disabled third-party 5h. The parser reports 100%/100%/0%;
disabled buckets are omitted. Canonical safe label `third-party-weekly`
represents original `3p-weekly` (labels begin with a letter). The actual
response supplied no reset timestamps, so these remain null and the existing
NOL gate does not treat the quota as verified. No external prompt or model
task is sent. Unknown shape/status/invalid fraction or duplicate bucket
fails closed. Cloud test used exact observed response shape as a fixture;
actual agy binary absent on cloud.

Claude `auth status` JSON is parsed by loggedIn plus Claude subscription
auth method/type, not exit success alone. Parent notebook actual loggedIn
true, authMethod claude.ai, subscriptionType pro. No account names, emails,
raw authentication data, or credentials are returned. API-key login does
not satisfy this subscription gate.

No agy executable task dispatch added: official read-only plan command
demonstrated by parent accepts prompt as argv, potentially exposing private
prompt to local process observers; private stdin contract, exact login/no
overage/reset evidence, and completion response verification remain
unconfirmed. Preserve HOLD rather than pretending a safe direct runner.
