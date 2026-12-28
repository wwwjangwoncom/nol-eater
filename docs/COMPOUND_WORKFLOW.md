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
