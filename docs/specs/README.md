# NOL-EATER v1.0-rc specification index
Candidate specifications for interoperability, not a claim that all product features are released or independently certified.

| ID | Contract |
|---|---|
| [SPEC-001](SPEC-001-ai-invocation.md) | CLI / stdio MCP |
| [SPEC-002](SPEC-002-node-manifest.md) | Content-address and integrity seal |
| [SPEC-003](SPEC-003-version-contract.md) | Version compatibility |
| [SPEC-004](SPEC-004-verification-trace.md) | Verification trace and inconclusive |
| [SPEC-005](SPEC-005-capability-boundary.md) | Capability and side-effect boundary |
| [SPEC-006](SPEC-006-signed-registry.md) | Signed local registry/discovery |

## 30-second quickstart (Node 24; from the project root)
```sh
node nol.mjs list
node nol.mjs inspect demo.double.v1
node nol.mjs run demo.double.v1 --input '{"version":"1.0.0","value":7}'
```
The last command produces a numeric result 14, stable result hash and zero extra LLM calls. Timing varies. Run `node --test docs/specs/tests/SPEC-00*.test.mjs` for conformance tests; `python docs/specs/tests/schema_check.py` for independent Draft 2020-12 validation (jsonschema required).

Freeze policy: pin each accepted spec's exact bytes, schemas, examples, tests and implementation revision by SHA-256. Changes affecting interpretation require a new revision and an explicit compatibility decision. No rewriting old locked evidence. The candidate must not be merged or presented as a released product until the independent product regression gate is resolved.

## Verified scope
See [VERIFICATION.md](VERIFICATION.md) for public preview verification and limitations. Specifications 002/004/005/006 add reference implementations; they are not yet integrated into every native/external interface.
