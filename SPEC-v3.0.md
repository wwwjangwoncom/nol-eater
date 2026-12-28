# NOL v3.0 alpha
On Windows install Python 3.13, Node 24, Rust, MSVC 2022. From the repository root run
```
pip install -r v3/requirements.txt nlohmann_json
$env:JSON_INCLUDE=python -c "import nlohmann_json as j; print(j.get_include())"
cargo fetch --locked --manifest-path v2/Cargo.toml
.\v2\build.cmd
.\v3\build.cmd
python -m v3.verify (1..17)
```
Use nol.cmd or python nol_v2.py. Set NOL_BACKEND to python (default), js, rust or cpp. Host handles files, network, time, budgets and orchestration. Kernels consume UTF-8 JSONL. Project files use sorted compact JSON, one LF. Pack inputs support regular JSON.

* nol-hub packs.json trustedPublicHex [httpPort rpcPort] serves signed manifests with name, version and nodes. GET /search?q=name and /download?pin=name@1.0.0. Unary gRPC /nol.Hub/Search and /nol.Hub/Download take JSON objects with q or pin. Validate with v3.hub.validate before use.
* migrate file targetVersion takes {"data":{"text":"abc"},"version":"1.0.0"}. Stable major versions 1, 2, 3 use text, value, payload respectively. Pass the original version to roll back.
* SDK examples for all four packages are in v3.verify.p3. Callbacks should operate on safe integers. C++ headers use add for registration.
* Graph example {"nodes":[{"deps":[],"id":"a","op":"sha","value":"hello"}]}. Operations are sha, join or check. Optional file supplies a relative UTF-8 source for watch. watch graph.json emits updates. snapshot graph.json directory stores resolved inputs and values. replay snapshot.json [id ...] restores and re-evaluates descendants. diff and blame take two JSON files and show zero-based byte offset (-1 equal) and changed IDs in document order.
* worker port serves POST /eval. schedule graph.json [port ...] uses loopback ports or a local pool. guarded file takes task {kind,inputs,value}, declared tokens and cost_micro plus limits {tokens,cost_micro,cpu_ms,memory_bytes,timeout_ms}. Only guarded runs in a limited process. llm provider prompt folder mock|replay uses synthetic rates. The Python API also accepts an adapter callback.
* pack name file accepts logs (line RLE), etl (CSV or JSON string rows), images (JSON filenames), qa (whitespace and merge markers), sql (destructive tokens), api (two OpenAPI paths maps inside two documents), index (line postings), release (commit subjects), secrets (marker hits), flaky (arrays of outcomes). Positions start at zero. See v3.verify.p10.
* audit .nol-v2/audit.jsonl [trustedHead] checks the left-growing Merkle tree. Each completed v3 CLI result commits its digest to a leaf and incorporates the previous root. Zero genesis is 64 zero digits. Keep the head separately to detect truncation. The log is locally mutable.

