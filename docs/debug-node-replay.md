# debug.node_replay.v1
Pure receipt verifier. Bind exact failed single node ID, input JSON and hash, bounded
runtime environment manifest and hash, normalized source SHA, original typed outcome
and hash. Two captured identical pre-patch replays must match the original result and
independent verified oracle must disagree. Missing/drifted evidence, unstable replay,
wrong node/source/env, equal oracle, or unverified patch scope produces HOLD.
One isolated patch may be verified only for the same node, distinct source SHA,
single-node scope attestation and two post-patch replays matching the independent oracle.
The step trace and breakpoint identify comparison phases, not instruction-level VM
breakpoints. The node does not execute source, mutate or apply patches, or prove
universal causality. Inputs support bounded JSON safe integral numbers; other numeric
types reject rather than silently diverge. Runtime LLM calls and external actions zero.

Use `tools/debug_replay_capture.py` for actual two-repeat Python/JS CLI capture of a
trusted checkout and pinned pure automation node. Captures source/input/env/outcome
hashes, actual wall time, raw stdout/stderr and exit code. No arbitrary executable
arguments or source evaluation. Host uses node-declared no-network capabilities;
this does not independently enforce OS sandboxing. Keep private fixture/log bytes private.
Use the two real public-safe fixtures under fixtures/debug_node_replay, which are
actual Python/JS captures of malformed now_kst +08:60 erroneously normalized to +09:00.
Original Notion rest suppression was reproduced, then the narrow raw +09:00 guard
was applied to Notion only. Rust exact baseline already rejects malformed offset.
Native C++ proof follows separately. No native replay-verifier implementation
claimed; replay receipt verifier is Python/JS, native target bug tests independent.
Viewer docs/debug-node-replay/index.html is static escaped HTML, no scripts or
external resources, actual two-receipt breakpoint trace.