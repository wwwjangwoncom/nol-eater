# Independent reproduction — V3.3 hardening candidate

No account, external service, LLM, or API key is needed for the proof itself.
Prerequisites: Python 3.13 (CI target) and declared v3/requirements.txt dependencies.
Install first, if not already installed: python -m pip install -r v3/requirements.txt.
This is setup time, not the proof's runtime. The proof uses only generated
fixtures, local temporary files, and a loopback HTTP server.

From a clean checkout of the candidate PR branch:

    git clone -b feat/v3.3-hardening https://github.com/wwwjangwoncom/nol-eater.git
    cd nol-eater
    python -m pip install -r v3/requirements.txt

One-line proof (JSON to stdout):

    python -B tools/v33_io_probe.py

Readable one-line output:

    python -B tools/v33_io_probe.py --format md

Save JSON and Markdown receipts in your local clone:

    python -B tools/v33_io_probe.py --json reports/v33-io-local.json --md reports/v33-io-local.md

Run independent repeat and malformed input regression:

    python -B tests/test_v33_io_probe.py

Exit 0 means all listed fixture checks succeeded; nonzero means FAIL. Seven retryable cases restore the original verified fixture, rather than a different approved payload.
The UNKNOWN-effect fixture deliberately verifies the existing transaction HOLD
(exit 4), not completion of that effect's reconciliation. The outer probe PASS
does not turn UNKNOWN into PASS, nor does it claim arbitrary network operations
are automatically safe to retry. No native backend or external service is claimed.

The deterministic result_sha256 excludes timing and machine metadata: repeat
it on the same version and compare the deterministic section. Raw measured
latency and the graph/search timing are separate; absolute numbers depend on
machine, OS, scheduler and filesystem. The local HTTP/strict schema guard in
this proof is an adapter around existing runtime primitives, not universal
HTTP or schema interception. The 10K discovery fixture measures exact address
lookup and selective execution, not full-text or semantic search. The first selective timing follows a full execution (it is first construction of the reverse index), not a cold process or cold graph.

## Independent issue / comment template (copy manually)

    Version / commit:
    OS and Python:
    Command:
    Result SHA-256:
    Verdict and failed fault, if any:
    Discovery node count / indexed median / linear median:
    Wall time:
    JSON receipt attached:
    Reproduction difference or limitation:

Please share your actual receipt rather than copying timing from the README.
No automated posting or contact is part of this package.
