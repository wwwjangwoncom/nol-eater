# Reproducible T12 one-fixture comparison

Same synthetic briefing: 3 measured NOL CLI-chain runs (3 process starts each), and 3 single-turn Gemini Neon Medium CLI responses. All six produce the identical semantic SHA-256. Median 0.403568 s versus 22.9099 s (56.77x for this fixture only); model provider reported 50,541 total tokens, NOL runtime LLM calls 0. No broad benchmark or billing claim. The LLM prompt requests no tool use; the returned provider envelope has no independent tool-use telemetry. The account quota fields have been removed from public logs; the private evidence contains the original safe capture. The offline replay does not invoke a provider or overwrite recorded data; live model reproduction requires separate authorization and verified subscription/no-overage conditions.

Run from repo root: `python3 docs/benchmarks/t12-ab/replay_nol.py`.
