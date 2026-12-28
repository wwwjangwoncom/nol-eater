# Native JavaScript automation preview (11 nodes)
Frozen base: 0bedaf48d93a930d0009c0b54d308a21172de392. No Python subprocess or package dependency in these JS implementations. All computation is local over caller-provided synthetic or authorized JSON; no API, persistence, notification delivery, OCR or publishing. Source files and helper are hash-pinned before execution. Runtime reports javascript-automation and extra_llm_calls=0.

## Run
```sh
node ./nol.mjs list --automation
node ./nol.mjs inspect notion.poll_diff.v1
node ./nol.mjs run notion.poll_diff.v1 --input "$(cat fixtures/automation_priority/notion.json)"
node ./nol.mjs run deals.board_html.v1 --input "$(cat fixtures/automation_secondary/deals.board_html.v1.json)"
node ./nol.mjs run auto --input "$(cat fixtures/automation_priority/notion.json)" --workflow '{"signature":"notion.poll_diff.v1","completed_runs":2,"locale":"ko"}'
```

Actual MCP stdio entry `node nol-mcp.mjs`: existing `nol_list` tool with `{"automation":true}` lists all 11 native automation nodes; `nol_inspect` and `nol_run` use exact ID and normal input JSON. Default list remains two existing geometry demo nodes. Existing MCP tool count unchanged. JS native automation dispatch differs from geometry demo executor; no claim that these 11 algorithms themselves run inside Rust/geometry.

Actual verification:
```sh
node src/tests/test_automation_js_cli.mjs
node src/tests/test_automation_secondary_js.mjs
python3 test-calendar-lead-js-diff.py
```
- Integrated CLI/MCP: 22 positive cross-language value/hash cases, 26 malformed/error parity cases, 123 CLI process invocations with empty PATH; actual 13 MCP messages including 11/11 exact fixture hash results. Auto workflow reuse and existing demo list/inspect/run verified. Tests invoke Python only as independent oracle.
- Secondary native JS module independent and integrated rerun: 41 positive + 30 negative Python parity cases. Calendar/lead additional 49 differential cases (actual Python CLI vs native JS result and hash). Fixture SHA hashes exactly equal Python (11/11).
- JS priority algorithms retain UTC microseconds and Slack timestamps using BigInt; shared canonical helper uses Python Unicode 15.0.0 casefold mapping generated at build time and marks retained Python float output types to match Python JSON canonical hashes for tested numeric cases. General arbitrary Unicode/version and all 2^64 binary64 edge values not exhaustively verified.
- No failures in the specified suites. Codex CLI login (existing ChatGPT account) was confirmed but read-only app-server initialization failed; implementation was completed directly. No extra API spending.
