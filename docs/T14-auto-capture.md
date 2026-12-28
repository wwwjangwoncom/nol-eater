# universe.auto_capture.v1

Based on the [room summary](https://www.notion.so/4444169c98f2813093d4f204dc4e13e6).
The reference implementation and its 206 private handoffs were unavailable.
The field conventions below define this branch's interoperability profile.
This is an explicit offline subcommand, with no automatic hooks or network calls.

## CLI

    python -I -S nol.py universe.auto_capture.v1 scan-handoffs handoffs --ledger state.json
    echo {"title":"Build","domain":"build","slug":"compile"} | python nol.py universe.auto_capture.v1 record --stdin --ledger state.json
    node nol.mjs universe.auto_capture.v1 export-graph --ledger state.json --out graph.json
    node nol.mjs universe.auto_capture.v1 status --ledger state.json

The echo example uses cmd.exe. Native executables accept the same arguments starting at the subcommand.
Default paths are handoffs/ and capture.json. Keep outputs outside the input tree.
Use one writer at a time. The writer creates a sibling .tmp exclusively, flushes it and replaces the destination.
A pre-existing temporary file blocks a changed write. Inspect it before removing it.
Invalid data returns JSON ok=false and exit 2. File errors may return exit 3.

## Data

Scan a dedicated directory recursively for UTF-8 JSON objects or Markdown files.
Use lowercase status completed, done or 완료 for finished work. In Markdown,
use a level-one heading and individual lines such as "status: completed" and "domain: docs".
Supported Markdown keys are title, status, domain, slug and parent_id.
Record accepts one UTF-8 JSON object from stdin and treats it as completed.

    {"title":"Build","domain":"build","slug":"compile","sources":["unit"],"parents":["docs.plan.0123456789ab"]}

Use a nonblank title, optional ASCII domain and slug (1–64 lowercase letters, digits,
underscores or hyphens), optional parent_id or parents, source or sources.
Defaults are other, an ASCII title slug or task, no parents, and the relative path or stdin.
Use an explicit slug for non-ASCII titles. The optional source_sha256 is a trusted upstream
content digest (64 lowercase hex digits). Otherwise hash exact input bytes including line endings.
A digest identifies one immutable node. The first metadata wins and unique sources merge.
Keep private information out of titles and source labels.

The ledger is a sorted JSON object keyed by domain.slug.sha12. A short ID collision fails.
Serialize compact UTF-8 JSON with sorted keys and a trailing LF. An absent ledger hashes as {} plus LF.
Graph nodes use rings 1–3 with angle_mdeg in thousandths of a degree. Parent edges are
emitted only when both nodes exist and differ. Without --out the graph is in the response.

## Reproduce on Windows

Use Python 3.13, Node 24, Rust stable and an x64 VS 2022 Developer Command Prompt.
C++ uses Windows CNG and nlohmann/json headers. Build from repository root.

    cargo build --locked --manifest-path src/cli/auto_capture/Cargo.toml --target-dir .git/build
    python -m pip install --target .git/headers nlohmann_json==3.12.0 --no-deps
    cl /std:c++17 /EHsc /utf-8 /I.git\headers\nlohmann_json\include /Fo.git\capture.obj /Fe.git\capture.exe src\cli\auto_capture\capture.cpp
    python tests/t14_parity.py .git/build/debug/nol-capture.exe .git/capture.exe

The test generates synthetic handoffs in separate temporary directories, compares all four
CLI responses and exact ledger and graph bytes, and checks failures leave the ledger untouched.
