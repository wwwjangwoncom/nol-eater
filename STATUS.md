# Ticket #9 native/QA preview

- Parent base: `13aa5177302de0ff5804d97c161d692dd22af4ef`; isolated branch `feat/ticket09-native-qa`. No push or main/master changes.
- The existing pinned two-node arithmetic CLI/MCP and JS execution core are unchanged. Python default remains arithmetic-compatible.
- C++17 and Rust native calculators parse op + IEEE-754 bits, execute finite binary64 arithmetic, and return exact result bits. Python handles canonical serialization and SHA; no claim of native independent SHA or general cross-language execution.
- Cloud C++ compiled and ran. Python/JS/C++ parity: 44 cases (22 inputs per example); required double(7) SHA-256 = 8527a891e224136950ff32ca212b45bc93f69fbb801c3b1ebedac52775f99e61. Rust compiler absent on cloud: UNSUPPORTED verified; actual Rust parity pending Windows compiler run. No fake green.
- QA: four separate deterministic Python-only validated-input nodes; no external calls, no file reads based on inputs, evidence authenticity remains UNVERIFIED. Social automation is not part of this bundle.
- Prior preview status remains: 50/57 regression, two examples, not a formal release. This isolated public checkout lacks full locked grader and verified-03b portable files; those could not be revalidated here. Existing public tracked files unchanged except specified CLI/docs additions.
- Key files: `nol.py` CLI adapter, `build_native.py` compiler invocation, `src/cli/native/nol_rust.rs` / `nol_cpp.cpp` independent arithmetic, `src/cli/qa_nodes.py` QA, `src/tests/test_ticket09_native_qa.py` tests.
- Additional runtime LLM calls: 0; no paid API, no deployment, no public push.
