# NOL-EATER v1.0-rc — integrated public source candidate

Merged reviewed CLI/MCP, SPEC-001–006 and four-backend/QA branches. Ported the verified Windows PATH-case fix and repinned both CLI cores (7ffe6a9d13cdcea162cd869b74b16a1c599dadbb62452526bea87c054f22b679).

Verified on this integrated public checkout: Node CLI/MCP 2 nodes, repeated hash and GUI parity, 9 negative cases and 9 MCP messages; dependency-free Python parity 318 successes, 2 matching rejections, 11 negatives, 3 integrity cases; SPEC 72/72 and 6/6 schemas; Rust/MSVC C++ actually built, 44 inputs identical canonical SHA across JS/Python/Rust/C++; 7 tests pass with one expected skip (missing Rust case separately checked on Linux), 4 QA contracts; tick coverage passes; 48 native branches pass using an existing hash-checked non-distributed native engine binary.

Separate full private Windows product candidate: 57/57 in a single isolated normal-mode run, 10,000 fuzz cases zero differences, 100-node Rust 13.4x specific measurement, original protected 03b 80/80 and grader unchanged. This is related candidate evidence, not a public RC 57-case suite. Claude Pro MCP actual result 14, 2.053 ms; Pickle Linux 14, 0.002 ms (reported) same hash. No additional runtime LLM calls for deterministic runs.

CLI: python3 ./nol.py list --all; node nol.mjs list; node nol-mcp.mjs. Native example compilation python3 build_native.py all. Specs: docs/specs/. Internal QA: manifest metadata, ticket references, object contracts, record IDs. No social automation.

Public RC is a source-only two-example interface and reference specification implementation, not a full desktop installer or general-language engine. Linux standalone full product regression, Windows GUI packaging and wider native coverage remain separate; locked grader hash 16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208. No private artifacts, secrets or generated native binaries committed.
