# NOL proof-carrying reference graphs (bounded v1)

An actual certificate is issued from the trusted local @R source, pinned registry and cold execution, not from a caller-supplied receipt. Verification recompiles the source, checks topology/ports/types/guarded demand and independently reruns the real locked pure nodes without cache. The proof contains source/graph/contract/catalog/input/output commitments, exact node pins, realized and potential demand, and one-level immutable child graph identity (no flattening).

```
python -B nol.py ref prove --source examples/nol-ref/selfhost.nol --input - --property selected_cases_exact_finite.v1 < examples/nol-ref/selfhost-input.synthetic.json > proof.json
python -B nol.py ref verify --source examples/nol-ref/selfhost.nol --input - --property selected_cases_exact_finite.v1 --certificate proof.json < examples/nol-ref/selfhost-input.synthetic.json
```

`--outputs parity` restricts demand; provide the same requested outputs and property at verification. A parent requires its actual `--attach` child source. The certificate SHA is SHA-256 of the canonical JSON certificate body excluding `certificate_sha256`; a compact graph artifact may reference that digest without embedding or verifying the certificate. File-byte SHA is a separate transport commitment.

The optional finite property actually executes `dev.test_selection.v1` over all four change subsets of two synthetic files, observing exact expected selected cases and zero model/external calls. It proves this finite tested domain, not arbitrary program semantics. The proof records exact contract type names such as `epoch_ms` (not physical unit inference). Trusted registry code and source verification remain the local trust boundary; this is not a theorem prover or proof of universal correctness, general impure execution, durable effects, or deeper child nesting. Blood/Rattle comparisons must preserve those different language and formal-verification scopes.

Unknown property, changed source/input, missing/changed graph reference, invalid cycle/ports/effect, forged rehashed certificate and malformed receipt fail closed. No arbitrary predicate code is executed. Proof results do not turn an underlying synthetic business HOLD into PASS.
