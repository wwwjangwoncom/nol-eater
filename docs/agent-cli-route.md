# agent.cli_route.v1

After registering the module in the CLI's pinned automation registry, run from repository root:

```sh
python3 ./nol.py run agent.cli_route.v1 --input "$(cat fixtures/cli_route/synthetic.json)"
```

This fixture is synthetic; it does not report any provider's actual status.

Selection order: validated matching NOL node; safe, authorized and capable Dot for a simple task; eligible official CLI; explicitly safe, capable and authorized Dot fallback; otherwise HOLD. List preferred node IDs or provider IDs in optional `priorities.catalog` and `priorities.clis`; other eligible routes remain alternatives. Matching capabilities and tools are separate. A candidate's required permissions must all be present in `task.granted_permissions`. For every eligible candidate, `tested`, authorization and confirmed zero cost must be true. CLI eligibility additionally requires official tool, installed, authenticated and enough quota to all be true. Use null for unknown status/evidence. Unknown, stale, future or unverified evidence never passes a candidate.

Evidence is caller-attested metadata, not discovered or independently authenticated by the node. Populate it only from an authorized trusted probe, with UNIX-second `checked_at` and lowercase SHA-256 evidence reference. Pass current time explicitly in `as_of` and freshness in `max_age_seconds` (maximum one hour). Do not pass credentials, commands, file paths or raw tool responses. The node emits an advisory choice, ordered explanations and fallback, with no environment probes or external actions and no additional model calls. Any dispatcher must separately enforce current permissions before executing a recommendation.

`result_sha256` hashes canonical compact key-sorted JSON of the returned decision fields, excluding the hash itself. Equivalent candidate ordering produces the same result hash; host wall time is not part of it.
