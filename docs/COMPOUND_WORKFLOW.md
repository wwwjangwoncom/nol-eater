# Compound workflows: reuse before build

**VS Code, built for AI agents — save the capability itself, not just the output.**

This preview treats the exact workflow identifier supplied by the caller as a stable signature. It is not semantic similarity, natural-language classification, or an assertion that a workflow was independently observed. The caller supplies completed-run count as explicit metadata, e.g. from its own history or work log. The CLI does not save history, store messages, capture personal data, or infer repeatability. Counts are labeled `caller_metadata_unverified`.

## Algorithm

1. Require a bounded lowercase workflow signature, integer completed count from 0 to 1,000,000, and optional locale. Only integrity-checked registries are eligible. No caller-supplied “verified” ID list.
2. For a signature exactly equal to a verified registered node ID, resolve that node; a directly requested verified ID can also be used, but conflicting two verified IDs fail closed. The node's original input and version checks still run.
3. If no verified node exists, return `FIRST_TIME_BUILD_REQUIRED`. The run returns `BUILD_REQUIRED`, a null result and no fabricated execution hash. It does not call any paid model, subscription, network, or build service.
4. When completed count is **greater than 2**, and no verified node exists, suggest exactly:
   - EN (default): **Add this as a reusable NOL-EATER node?**
   - KO (`ko` or Korean locale): **놀이터에 추가할까요?**
5. A verified reuse never asks this question, keeps the existing result SHA unchanged, and consumes zero additional runtime LLM calls. A user or authorized development agent can separately decide to build and verify a reusable node. No automatic promotion or registration.

## CLI

The existing `nol run <id> --input <json>` and result format remain unchanged without explicit workflow metadata. Use the opt-in flag for new metadata:

```sh
node nol.mjs preflight --workflow '{"signature":"report.monthly.v1","completed_runs":3,"locale":"ko"}'
node nol.mjs run auto --input '{"version":"1.0.0","value":7}' --workflow '{"signature":"demo.double.v1","completed_runs":4}'
python3 nol.py preflight --workflow '{"signature":"report.monthly.v1","completed_runs":3}'
python3 nol.py run auto --input '{"version":"1.0.0","value":7}' --workflow '{"signature":"demo.double.v1","completed_runs":4}'
```

`resolve` aliases `preflight`. Both preflight commands are read-only. For the pinned double example, numeric result 14 and existing SHA-256 `8527a891e224136950ff32ca212b45bc93f69fbb801c3b1ebedac52775f99e61` remain unchanged. With metadata, successful results add `workflow_resolution` and `node_suggestion` (null for verified reuse). The JS/MCP surface resolves its pinned arithmetic nodes and its actual registered native JavaScript automation nodes. Python resolves its own additional integrity-checked registries; native Rust/C++ execution requires the independently built and verified binary for the selected node. A node outside a runtime's registry is not falsely reported as reusable by that runtime.

## MCP

The existing three MCP tools remain. Call `nol_run` with optional `workflow`; set `node_id:"auto"` and `preflight:true` to resolve without execution (supply empty input object). No new MCP tool name and no extra runtime dependency.

```json
{"name":"nol_run","arguments":{"node_id":"auto","input":{},"preflight":true,"workflow":{"signature":"report.monthly.v1","completed_runs":3,"locale":"en"}}}
```

## GUI status

The existing public GUI source contains an optional display hook for exact server-supplied `node_suggestion` responses. It does not infer signatures or trigger builds, subscriptions, or paid calls. The public repository lacks the GUI service endpoint runtime, so an end-to-end GUI workflow is **unverified**, not claimed complete. Existing ordinary GUI and engine code are not used as proof of the new routing path.

## Verification

`node src/tests/test_workflow_reuse.mjs` exercises JS/Python preflight parity, actual CLI/MCP calls, result-hash preservation, explicit-ID conflicts, threshold/localization, malformed metadata/tampering rejection, additional Python QA reuse and first-time route without execution. Existing ticket07 tests remain separate regression checks. No external models are invoked by runtime.

## Persistent local compound execution (preview)
The executable dependency-free JavaScript surface can now execute an explicit 2–16-step ordered compound plan against pinned registries. The plan signature is derived from ordered node IDs, pinned source SHA-256s, and literal/previous-numeric connection topology, not caller-supplied counts or data values. Every successful whole plan atomically increments the local digest-only history, shared across UI, CLI and MCP (within the same checkout). Failed plans and invalid/unverified nodes do not increment history. At the third successful completion the UI suggests registering the compound; no automatic promotion. There is no semantic inference, external activity surveillance, or storage of raw input/output/chat/account identifiers. The bounded history stores only format, digest keys and counts in ignored .nol-workflow/history.json, with exclusive lock; a corrupt or locked history fails closed. This is scoped to compounds executed via these interfaces; opaque external work is not observed.

```sh
node nol.mjs compound --plan '{"locale":"ko","steps":[{"node_id":"demo.add_one.v1","input":{"version":"1.0.0","value":7}},{"node_id":"demo.double.v1","from_previous":true}]}'
node nol-workflow-ui.mjs
```

The workflow GUI is a real local loopback-only standalone interface using the actual pinned node registry/execution. It is not the original 3D desktop GUI (whose public service runtime remains absent). MCP preserves the existing three tools: use nol_run with arguments node_id=compound, input={}, compound=<plan>. Browser E2E test uses actual installed Chromium in a fresh isolated profile: node src/tests/test_workflow_gui.mjs screenshot.png. The test must use an untouched checkout without prior history. No paid runtime calls.

## NOL-B19: semantic duplicate review before first-time build (opt-in, model-free)

`resolve_workflow(meta, verified_ids, requested_id, candidate=None, catalog=None)` (Python) and `resolveWorkflow(meta, verifiedIds, requestedId, candidate, catalog)` (JS) accept two optional arguments. With `candidate` absent the output is byte-for-byte the original shape; exact verified-ID and exact-signature reuse are resolved first and never gain a `semantic_review` key.

- **candidate** (untrusted, strict): `name` (required, ≤128 chars), `tags` (≤16 strings, ≤64 chars), `description` (≤1024 chars), `input_signature`, `output_signature` (bounded lowercase identifiers). Unknown keys fail `WORKFLOW_SCHEMA`.
- **catalog** (trusted caller input only, ≤256 entries): the same fields plus `id`. Every `id` must be unique and already in the caller's integrity-checked `verified_ids`. It is never inferred from workflow metadata (`verified_ids` in metadata is still rejected).

### Score (no model calls, integer arithmetic for JS/Python parity)

Text is NFKC-normalized, uppercased then lowercased and split into Unicode letter/number tokens. Per field, overlap is Jaccard in basis points (`shared*10000 // union`). `score_bp = (45*name + 25*tags + 30*description) // 100`. A field missing on either side scores 0 and is listed in `missing_evidence`.

A catalog entry is a **clear duplicate** only if all hold: input and output signatures both present and exactly equal; name, tags and description all present on both sides; `score_bp >= 7500`; at least two fields `>= 5000`. Incompatible or missing signatures, or missing evidence, can never be clear.

### Result

If a clear duplicate exists and no exact reuse matched, the route is `SEMANTIC_REVIEW_REQUIRED` (instead of `FIRST_TIME_BUILD_REQUIRED`), `node_id` is null, `node_suggestion` is null, and `semantic_review` lists `candidate_ids`, up to 5 `matches` (score ≥ 4000) ordered by `score_bp` descending then `id` ascending, each with per-field scores and shared-token evidence. Otherwise the original route is kept and `semantic_review.status` is `NO_CLEAR_DUPLICATE`.

This is lexical overlap, not a claim of semantic equivalence. Nothing is executed or merged. To proceed, the caller explicitly requests one existing verified ID (`explicit_verified_id`), or makes its own explicit build decision outside this function.

Tests: `node src/tests/test_workflow_semantic_dedup.mjs` (JS/Python parity: renamed duplicate, incompatible/missing signatures, missing evidence, stable ties, Unicode/Korean, malformed/oversized, non-duplicate).

B19 normalization uses NFKC, uppercase-then-lowercase (not full Unicode casefold) and removes English articles a/an/the. Fixed small lexical aliases maker→generator and builds→build are matched identically in both runtimes. These are heuristics, not semantic proof.

CLI/MCP integration: place the descriptor under `workflow.candidate`; the runtime builds the catalog exclusively from its existing pinned verified registry and rejects caller `catalog` or `verified_ids`. For explicit string port contracts, signatures are `sha256:` followed by SHA-256 of exact UTF-8 port text (for example `scalar@^1.0.0`). When an output/input contract is absent from pinned metadata, it is not invented: incomplete records cannot be a clear duplicate, only advisory candidates. Python/JS registry coverage can differ. `run --workflow` returns `SEMANTIC_REVIEW_REQUIRED`, no result or result hash, for clear duplicates. Explicit verified ID reuse remains possible; review is never consent to execute.
