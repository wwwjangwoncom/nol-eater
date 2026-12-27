# Ticket #9 native/QA preview

- Parent base: `13aa5177302de0ff5804d97c161d692dd22af4ef`; isolated branch `feat/ticket09-native-qa`. Main/master unchanged; authorized separate preview publication only.
- The existing pinned two-node arithmetic CLI/MCP and JS execution core are unchanged. Python default remains arithmetic-compatible.
- C++17 and Rust native calculators parse op + IEEE-754 bits, execute finite binary64 arithmetic, and return exact result bits. Python handles canonical serialization and SHA; no claim of native independent SHA or general cross-language execution.
- Cloud C++ compiled and ran. Python/JS/C++ parity: 44 cases (22 inputs per example); required double(7) SHA-256 = 8527a891e224136950ff32ca212b45bc93f69fbb801c3b1ebedac52775f99e61. Rust compiler absent on cloud: UNSUPPORTED verified. Windows Rust and MSVC C++ both built and ran: 44 inputs checked across JS/Python/Rust/C++, identical results and canonical SHA-256; 7 tests passed, 1 expected skip (missing-Rust branch, already checked on Linux). No fake green.
- QA: four separate deterministic Python-only validated-input nodes; no external calls, no file reads based on inputs, evidence authenticity remains UNVERIFIED. Social automation is not part of this bundle.
- Prior preview status remains: 50/57 regression, two examples, not a formal release. Locked grader SHA-256 verified in this Windows checkout; verified-03b portable files are not part of the public source checkout. Existing public tracked files unchanged except specified CLI/docs additions.
- Key files: `nol.py` CLI adapter, `build_native.py` compiler invocation, `src/cli/native/nol_rust.rs` / `nol_cpp.cpp` independent arithmetic, `src/cli/qa_nodes.py` QA, `src/tests/test_ticket09_native_qa.py` tests.
- Additional runtime LLM calls: 0; no paid API, no deployment.
