# Pickle #12 priority-model A — actual install-free entrypoint evidence

Base f6f78f8eb5c1b435c8564ecf09f51f6df7e92807 (v1.0 source; main/v1.0 tag and protected 03b/grader untouched).
Implemented new nol_start.py, tools/build_nol_zipapp.py, tools/nol_zipapp_main.py, test_quickstart_entrypoint.py, README quickstart section.

## Actual requested CLI delegation
Antigravity official agy usage --json confirmed Gemini subscription remaining weekly 98.526877%, five-hour 96.107513%; other third-party group weekly exhausted. Then one genuine plan-only invocation of Gemini Helium Low: --no-server --settings {"useG1Credits":false,"modelProvider":""} --sandbox --mode plan --model gemini-helium-low --disable-slash-commands --output-format json --print. No private data in prompt; generic public Python CLI design only. CLI status SUCCESS, 1 turn, duration 6.9149587s; input 13076/output 1146/thinking 139/total 14222 tokens (as reported by provider); no paid fallback, credits explicitly disabled. This is a development subscription invocation, not a zero-token development claim. Proposal recommended runpy wrapper and zipapp but omitted pinned dependencies and misused SystemExit(main returning dict). Adopted the runpy wrapper and deterministic ZIP idea, corrected archive staging, pinned core verification and exit handling. Implementation/test by internal worker after actual model proposal; no claim model authored verified patch.

## Verification
Actual Windows Python 3.13.13 already available. Test command: python -I -B -X utf8 -m unittest discover -s src/tests -p test_quickstart_entrypoint.py
Result: PASS (1 test encompassing all checks), 7.220s test wall-time. Fresh empty temporary cwd, PATH="", curated OS runtime variables only, -I -B -X utf8; no virtualenv or pip install. This is NOT bare OS installation testing. Linux/macOS not yet rerun.
- Source whole process ms: 451.637,388.085,366.338.
- Single-file .pyz whole process ms: 977.031,1043.530,970.983, including extraction/process startup.
- Two complete fixture proofs per quickstart, three source and three package runs (12 matching proof results), additional runtime LLM calls 0.
- Two offline builds independently produced byte-identical .pyz SHA-256 6365c0829fef09d4f24445fb923066c7caaee847020df9462a7735a5e14ed0a8, 795638 bytes, same trusted source bytes. Attempted overwrite rejected, old hash intact.
- Explicit 50,000+ byte local JSON input via --input-file worked both local and .pyz, avoids Windows CLI argument length limitation. Existing automation list identical; quiet room exit1 preserved; pyz native backend unsupported explicitly.
- Mutated payload, duplicate ZIP members and traversal rejected by package loader; no traversal output created. External publisher SHA still required before executing an unknown archive: embedded manifest is integrity check, not signature/authentication. Loader executes trusted source only; not general sandbox.
- Protected artifact bytes and nol.py SHA unchanged (before/after test), no main changes/push/published package/actual API calls.

Package is local-only source artifact; no new external dependencies. Builder checks pinned automation, core, registry, QA and workflow hashes before package creation, excludes private data/credentials/native binaries. Package execution uses installed Python. User may keep extracted source or build/verify the local pyz; no remote registry or curl|sh required. For non-Python lanes use existing separately authorized native build/CLI. T11 integrated branch will need its own rebuild and tests; these timings/hash are exact f6f78f8-derived new source only.
