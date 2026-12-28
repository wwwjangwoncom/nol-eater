# task.eta_progress.v1

Offline advisory stage-count progress and dependency-aware remaining time. Input is exactly
`{"stages":[{"id":"stage-a","depends_on":[],"status":"completed","actual_ms":120,"elapsed_ms":null,"history_ms":[100,120,150]}]}`.
1–100 unique stages; ASCII identifiers, known unique dependency IDs, acyclic graph.
Completed requires positive measured actual duration; running requires nonnegative measured
elapsed duration; pending/blocked require both null. A stage marked started/completed
requires all dependencies completed. Histories are caller-provided with 0–100 positive
duration samples, integer-equivalent finite numbers, maximum 2,592,000,000 ms per value.

Completed progress is stage count, not time-weighted or wall-clock completion. Actual
duration sum is not elapsed wall time. Pending/running estimates use at least 3 historical
samples, middle value or rounded-up mean of middle pair; running elapsed subtracts only
when below median. Blocked, insufficient history, or elapsed >= median produces HOLD
and no overall ETA. Valid complete input produces COMPLETE/0, otherwise ESTIMATED.
Critical path assumes all ready tasks can run concurrently, no worker capacity or
calendar constraints; no confidence interval or deadline promise. The node neither
measures current time nor proves caller-provided history authentic. All outputs have
canonical SHA-256 and external_actions=extra_llm_calls=0.

C++ uses the pre-existing Phase2A header helpers. Build the standalone runner with C++17,
JsonCpp and OpenSSL. `NOL_ETA_CPP=/absolute/path/to/binary python3 src/tests/test_launch_eta_progress.py`
runs actual Python/JS/C++ parity.
