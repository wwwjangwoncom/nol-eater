# Local plugin node clusters (T13-B)

A plugin is a graph cluster of stable, host-known tool nodes, never an installer
or arbitrary executable package. v1 supports a connected linear pipeline with
one text input and one text output. More graph types and arbitrary MCP servers
are not claimed. Manifest JSON must have exact fields: format
(nol-node-cluster/1), id, version (1.0.0), nodes, edges and signature (null
or {algorithm:ed25519,value:<128 lower-case hex chars>}). Each node has
id (prefixed by cluster ID), tool_id, tool_sha256, and capabilities:[].
Each edge has from and to.

The descriptor hash and manifest payload hash use the project-defined sorted
compact UTF-8 JSON serialization, not a claim of general RFC8785 conformance.
Payload excludes signature. Ed25519 signs bytes
b"nol-node-cluster/1\\0" concatenated with canonical payload. The operator obtains
the public key and expected payload SHA through a separate trusted path.
Optional cryptography dependency is required for signed verification; absence
fails closed, not downgraded to unsigned. Explicit unsigned-local-pinned is
allowed only with null signature and out-of-band digest. A signer supplied by
the manifest is never trusted. Node execution requires exact grants both at
attach and run. The signed lane is actually tested with an ephemeral synthetic
key, not an assertion of upstream publisher identity.

Host command (state directory must already exist, only user-controlled path):

    python -I -B -X utf8 src/cli/plugin_host.py --state-dir LOCAL_DIR attach --manifest MANIFEST.json --pin PAYLOAD_SHA --trust-unsigned-local --grant local.json_format.v1 --grant local.text_sha256.v1
    python -I -B -X utf8 src/cli/plugin_host.py --state-dir LOCAL_DIR list
    python -I -B -X utf8 src/cli/plugin_host.py --state-dir LOCAL_DIR verify CLUSTER_ID --pin PAYLOAD_SHA
    python -I -B -X utf8 src/cli/plugin_host.py --state-dir LOCAL_DIR run CLUSTER_ID --pin PAYLOAD_SHA --input-text JSON_TEXT --grant local.json_format.v1 --grant local.text_sha256.v1
    python -I -B -X utf8 src/cli/plugin_host.py --state-dir LOCAL_DIR detach CLUSTER_ID --pin PAYLOAD_SHA

add is attach; remove is logical detach (retains immutable graph/trust metadata
for reuse, not physical deletion). Reattaching identical content restores
exact previous graph and store SHA. Changing a retained cluster ID's content
or signer is refused; this prevents silent downgrade/rollback within v1.
Atomic replacement and exclusive lock preserve old file on write failure.
An interrupted owner lock is fail closed and requires independent operator
recovery. No plugin ever receives filesystem paths or argv; fixed stdlib
json.tool and SHA256 adapter receive UTF-8 text through stdin, controlled
minimal environment, no shell, timeout, input/complexity/output bounds.
The host's installed interpreter, stdlib, validator, and caller-selected store
are trusted. No OS sandbox or same-user adversarial concurrent filesystem
protection is asserted: path checks reject existing symlinks/reparse points,
hard links, traversal and Windows UNC/ADS; local attacker TOCTOU and tamper
of the entire trusted store are outside this v1. No network/download/external
command permissions or public deployment. No external LLM at runtime.

Pure nodes: plugin.manifest.v1 validates trust/pin/topology and returns canonical
graph. plugin.cluster_verify.v1 validates exact attach/detach/reuse structural
receipts, expected graph hashes and identity; does not authenticate runtime
attestation by itself. Host emits actual lifecycle receipts. Root CLI integration
adds this module to AUTOMATION_PINS with its exact raw file hash and may provide
nol plugin / nol install aliases without changing old commands.
