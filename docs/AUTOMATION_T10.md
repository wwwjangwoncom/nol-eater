# T10 offline automation contracts

All nodes are standard-library Python and accept bounded caller-provided JSON. Examples are synthetic, no private account, message, company, location, contact or shipment data. No network, file traversal, LLM API, third-party login, payment, posting, actual import/export filing, calendar mutation, deletion, or background scheduler. These are local policy/decision components: they do not authenticate data providers or independently confirm real-world facts.

| Node | Input example | Output/contract |
|---|---|---|
| notion.poll_diff.v1 | fixtures/automation_priority/notion.json | Change list, cursor, should_fire; optional explicit rest holds cursor |
| mail.triage_filter.v1 | fixtures/automation_priority/mail.json | passed/blocked with reason; only important sender or reply passes; mute/no-reply/promotions etc are reasons; no send |
| slack.thread_diff.v1 | fixtures/automation_priority/slack.json | new_messages, next_last_ts, should_fire; Decimal timestamps, self excluded from messages |
| radar.metrics_diff.v1 | fixtures/automation_priority/radar.json | Flat signed deltas, increased keys, positive notification only, opt-in rest |
| calendar.event_check.v1 | fixtures/automation_secondary/calendar.event_check.v1.json | Duplicate/overlapping supplied times, prep timestamp; no booking |
| customs.shipment_verify.v1 | fixtures/automation_secondary/customs.shipment_verify.v1.json | Hashed verified evidence linking shipment and origin, missing required and optional documents; C/O optional when CI sufficiently supports origin; FTA unconfirmed, no filing |
| patec.lead_filter.v1 | fixtures/automation_secondary/patec.lead_filter.v1.json | Exact canonical URL/company duplicates, mute filter; no outreach |
| patec.outro_contact_check.v1 | fixtures/automation_secondary/patec.outro_contact_check.v1.json | Text-presence check only; blank/null or absent evidence included in missing lists; no OCR/live verification |
| daily.midnight_stats.v1 | fixtures/automation_secondary/daily.midnight_stats.v1.json | stats, verified (schema-level only), journal_template, empty drip_line, hash |
| deals.board_html.v1 | fixtures/automation_secondary/deals.board_html.v1.json | KST date, supplied location/distance (max radius 5km), carrier excludes SKT/KT-only, expired unfinished excluded, completed retained; exclusion reasons, escaped static green detail link |
| briefing.rank_pack.v1 | fixtures/automation_secondary/briefing.rank_pack.v1.json | deduped, dropped_duplicates, with_dday, ranked, cards_json, hash; exact source/id only, date ranking then lower numeric priority, no cross-source inference |
| agent.cli_route.v1 | fixtures/cli_route/synthetic.json | Advisory selection over caller-attested evidence; validated node first, safe simple direct task before CLI, otherwise authorized official CLI with quota/evidence or HOLD |

Run:
```sh
python3 ./nol.py list --automation
python3 ./nol.py inspect calendar.event_check.v1
python3 ./nol.py run calendar.event_check.v1 --input "$(cat fixtures/automation_secondary/calendar.event_check.v1.json)"
sh ./check.sh
```

The Python CLI emits exactly one JSON result document; exit 0 means valid computation, not necessarily an action. Polling integrations inspect `result.value.should_fire` explicitly (only the four gate nodes provide it as documented), commit returned cursors only after authorized handling, and treat exit 1 as a fault, not quiet. Errors must not be converted into fabricated success. The test script is not an operational poller. Each successful result carries SHA-256 of canonical result JSON in its CLI envelope, a measured function duration, a backend label, and extra runtime LLM calls 0. Replay compares value/hash, never wall time.

T10 workflow repeat count currently comes from explicit caller metadata, not durable self-learning, automatic observation, or independent count verification. JS/MCP scope is the original two arithmetic examples; the actual additional registry is Python-only. GUI source hook is not a live verification.

## Exact synthetic fixture result hashes

| Node | CLI result_sha256 |
|---|---|
| `agent.cli_route.v1` | `1b63ea20f997242e371ee3e964a5da2b100752b904b8229bf13c36070964bd2b` |
| `briefing.rank_pack.v1` | `5ad6c9b1589b915ff91b3026541e9cd5667f2206833caeb6d4cadeaf544cb29f` |
| `calendar.event_check.v1` | `c034a55e777a43de10e99e81054ceb4d351fc2c973e96e3ff2a00cc988da7dad` |
| `customs.shipment_verify.v1` | `ac20e81293bc097c7de6ac49781a3221b0cdfbb991de88e4a9d43461cc3e8e4e` |
| `daily.midnight_stats.v1` | `b5e17f82238a4e2d884777745823151aa35ef76618d72f496089230649fd5f0c` |
| `deals.board_html.v1` | `1afcb79b735afd9f0704201590527dccecb22e04e61962ef54a39a487b4a0c49` |
| `mail.triage_filter.v1` | `034cae8257011cacc24356ef5d6768f4520772fd91acf5859b0fead26c625472` |
| `notion.poll_diff.v1` | `a08428f8e34a3b8771907b97e21a7549c4cd710e39845598aad9f783a1c08a03` |
| `patec.lead_filter.v1` | `2fe4d71b70cd90c7999ca130f9d4ce0412eff5aa5eaaddf602a7b4c3fc3a434c` |
| `patec.outro_contact_check.v1` | `d0ece896be853eee0549f853f5b628055db1755b4bf94dcaae8e9b29fce5fce9` |
| `radar.metrics_diff.v1` | `c72ae3bdd7d8edf8d13a62cf373b8d63762333a92d68091b3030bc4aa1b001e7` |
| `slack.thread_diff.v1` | `7470f4ee87fb101bf7d6a1333b2d58040ab67d7519e0010e9888c1d133fd2174` |
