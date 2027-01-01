# NOL locked reference graph language (v1)
 
NOL @R is an additive, deterministic reference-graph form. Existing NOL AST/VM/native arithmetic and @G body-based geometry remain unchanged.

Run the actual six-node selfhost fixture, without a model call:

```sh
python -B nol.py ref compile --source examples/nol-ref/selfhost.nol
python -B nol.py ref run --source examples/nol-ref/selfhost.nol --input - < examples/nol-ref/selfhost-input.synthetic.json
python -B nol.py ref format --source examples/nol-ref/selfhost.nol
python -B nol.py ref run --source examples/nol-ref/parent.nol --attach examples/nol-ref/selfhost.nol --input - < examples/nol-ref/selfhost-input.synthetic.json
```

The fixture is synthetic, not a live model roster or an actual test receipt. Its QA aggregation correctly returns HOLD for missing observation. The program runs six real registered NOL leaf nodes; execution status is not authority to publish or proof that tests passed.

- Declare each node by immutable ID, version and source SHA-256; typed effect contract is separately hashed into the graph identity. Only vetted pure deterministic nodes are available.
- Connect exact named ports; the distinct `epoch_ms` type rejects ordinary number and float inputs. The registered node still checks its own domain schema. There is no general physical-units inference or dependent type proof.
- Two complementary boolean guards may merge into one port. Static validation includes dormant branches; only demanded nodes execute. Ambiguous ports, wrong pin, cycle, invalid type and required-input omission are rejected with line/column diagnostics.
- The canonical graph hash ignores statement order and source comments; the formatter round-trips the graph, not the original whitespace/comment bytes. Measured sample source 1,546 bytes versus its 2,563-byte compact canonical graph JSON (same semantics; 39.68% smaller). Token count HOLD: local tokenizer vocabulary cache absent; no token estimate substituted.
- A child graph is attached using its immutable graph SHA as a versioned reference. It retains internal node identities/ports/dependencies/receipts. Parent contains one reference; detach removes that connection only. Current nesting is one level; child execution returns all its declared outputs (cross-boundary partial-output demand is not yet implemented). Process-local verified pure cache is not a durable external-effect or test-PASS cache.
- Actual CLI output SHA for the six-node fixture: `00c67b4551aff58ca3389f0fbdd39097eb73169fc41807d423faafed062a5e5a`. Graph SHA: `039eed11a9d134d0aa97e5eadd674a8242d4fedf3242b0a5b7fd2f80074eee38`. Source pin and contract checks establish checked provenance, not formal mathematical proof. No model calls, no actual network or host side-effects by the graph.

## Honest competitor categories (official source checked)

| Project | Strong verified direction | Relationship to NOL @R |
|---|---|---|
| [Blood](https://github.com/anomalyco/blood), MIT | Native/WASM systems language; incremental check/test, declared services, property/model checking, structured concurrency | NOL's scoped workflow reference reuse is a different layer; full build/runtime comparison HOLD. Upstream states pre-alpha and experimental Windows support. |
| [Rattle](https://github.com/anthropics/rattle), Apache-2.0 with notices | Rust-like dependent types/AnTT contracts, formal MIR and verified x86 lowering | NOL has deterministic source-bound graph receipts, not machine-checked functional correctness. Upstream research preview has known holes and trusted frontend/environment assumptions. |
| [DSPy](https://dspy.ai/getting-started/program-dont-prompt/), [BAML](https://docs.boundaryml.com/examples/prompt-engineering/chain-of-thought) | Typed model signatures and structured language-model I/O | @R only deterministic locked node composition, not stochastic prompt optimization. |
| [LMQL](https://lmql.ai/docs/language/constraints.html), [Guidance](https://github.com/guidance-ai/guidance) | Constrained language-model generation/grammar | Different inference-layer task; no claims of model decoding acceleration. |
| [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) | Durable workflow, streaming, approval | @R reference execution is local process-scoped and pure; durable impure effects not yet covered. |
| [Mojo](https://docs.modular.com/) | CPU/GPU systems/numeric programming | Different kernel layer; no universal performance comparison. |

Neither Blood nor Rattle compiler was installed/available on the current host, so executable same-task cross-language results are HOLD, not invented. Independent Gemini review emphasized typed effect boundaries, domain predicates, exact branch receipts and formal-proof scope. The initial @R compiler implements a closed pure effect admission rule, typed named ports and source/contract SHA bindings; generalized effects, dependent contracts and nested output-demand optimization remain explicit limits.
