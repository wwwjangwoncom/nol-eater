# Native Rust automation preview

Independent Rust JSON-to-JSON implementations for T10 gates; no Python interpreter,
external model, network, file or account action in the native semantic engine.
The direct executable accepts the exact node ID as argv and supplied JSON on stdin.
It emits result + canonical SHA-256 metadata. Python CLI is an optional pinned
transport/dispatch wrapper only; it cannot compute or substitute the Rust result.

## Build (installed compiler and cached dependencies only)

```sh
python3 build_automation_rust.py
python3 nol.py run radar.metrics_diff.v1 --input "$(cat fixtures/automation_priority/radar.json)" --backend rust
```

The build is Cargo offline and locked, in a **unique target directory per
invocation**. This prevents stale cross-checkout executables. It verifies exact
source and lock pins, records binary SHA-256, and the Python wrapper refuses
unbuilt, changed or unsupported native binaries. No auto-install or paid API.
Windows PowerShell can use `python` and local JSON text via Get-Content -Raw.

Direct native use after Cargo offline build:
```sh
cd src/cli/native/automation-rust
cargo build --locked --offline --release --target-dir target-isolated
# Linux/macOS path; Windows executable has .exe suffix.
./target-isolated/release/nol-automation-rust radar.metrics_diff.v1 < ../../../../fixtures/automation_priority/radar.json
```

All 11 original T10 automation nodes have true Rust implementations.
The developer route node is not ported here. Notion chat-room and approved
promo-draft capture are separate extensions: no Notion API, live post,
publication, external action, or social targeting. For direct Notion room
CLI: poll with changes / post / status exit 0, quiet poll exit 1 with valid
result and its SHA, invalid scope/input exit 2. Other node invalid inputs exit 1.
The original Python CLI transport may use its existing notification wrapper
for quiet semantics.

## Contracts and scope

- Input object/array/type constraints, duplicate IDs and source-specific
  validation remain fail-closed; duplicate decoded JSON keys are rejected.
- Exact decimal Slack cursor avoids float precision drift; local date/time
  calculations use explicit timezone inputs only. No current clock is used
  for decisions; duration is measured separately.
- Canonical object ordering and numeric formatting preserve fixture hashes.
  Unicode 15.0 case-fold table was generated at development time from
  CPython Unicode data, with no runtime Python; NFKC/NFC uses the pinned
  unicode-normalization dependency. Exact Unicode/URL/float semantics over
  every possible input are **not exhaustively proved**; the tested synthetic
  fixtures and negative cases are the demonstrated scope.
- Contact text checks are advisory, not proof a real number, QR or website
  is active; shipment evidence checks do not establish legal FTA eligibility.
- All fixtures public-safe synthetic. No private records, files, secrets or
  published artifacts. The Python test harness invokes Rust executable and
  compares exact expected results/hashes produced by Python reference;
  it is not involved in runtime computation.

## Third-party provenance

Cargo.lock pins cached public dependencies; direct crate versions: serde_json
1.0.157, regex 1.13.2, chrono 0.4.45, sha2 0.10.9, unicode-normalization
0.1.26. Their own package licenses apply; source-only bundle does not vendor
crate source or binaries. Casefold mapping derives Unicode 15.0.0 character
casefold properties via CPython 3.12 standard Unicode support (Unicode
Consortium data license: https://www.unicode.org/license.txt).
