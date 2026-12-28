"""NOL plugin is a pinned graph cluster, not a package installer.

v1 deliberately supports only an ordered, connected text pipeline of host-known
nodes. No executable path, command, argument, URL, script, or file permission
can be supplied by a manifest. Signature verification is optional but fail-closed.
"""
import hashlib
import json
import re

NODE = "plugin.manifest.v1"
VERIFY = "plugin.cluster_verify.v1"
IDS = {NODE: "Validate pinned local tool node cluster and explicit trust",
       VERIFY: "Verify structural attach-detach-reuse graph receipts"}
SIGN_DOMAIN = b"nol-node-cluster/1\0"
MAX_NODES = 16
ID = re.compile(r"[a-z][a-z0-9_.-]{0,79}\Z")
HEX = re.compile(r"[0-9a-f]{64}\Z")
SIGNATURE = re.compile(r"[0-9a-f]{128}\Z")
TOOLS = {
    "local.json_format.v1": {
        "input": "text.v1", "output": "text.v1", "adapter": "python-stdlib-json-tool-v1",
        "command": ["-I", "-S", "-B", "-X", "utf8", "-m", "json.tool"],
        "capabilities": []
    },
    "local.text_sha256.v1": {
        "input": "text.v1", "output": "text.v1", "adapter": "python-stdlib-sha256-v1",
        "command": ["-I", "-S", "-B", "-X", "utf8", "-c",
                    "import hashlib,sys; sys.stdout.write(hashlib.sha256(sys.stdin.buffer.read()).hexdigest())"],
        "capabilities": []
    },
}


def canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def require(condition, message):
    if not condition:
        raise ValueError(message)


def exact(value, fields):
    require(type(value) is dict and set(value) == set(fields.split()), "unexpected field or type")


def identifier(value):
    require(type(value) is str and ID.fullmatch(value) is not None, "invalid identifier")
    require(not value.endswith(".") and value.split(".")[0] not in {"con","nul","aux","prn",*[f"com{i}" for i in range(1,10)],*[f"lpt{i}" for i in range(1,10)]}, "reserved identifier")
    return value


def digest(value):
    require(type(value) is str and HEX.fullmatch(value) is not None, "invalid SHA256")
    return value


def payload(manifest):
    exact(manifest, "format id version nodes edges signature")
    return {k: manifest[k] for k in ("format", "id", "version", "nodes", "edges")}


def validate(manifest, trust, grants):
    body = payload(manifest)
    require(body["format"] == "nol-node-cluster/1" and body["version"] == "1.0.0", "unsupported format")
    cluster_id = identifier(body["id"])
    nodes = body["nodes"]
    require(type(nodes) is list and 1 <= len(nodes) <= MAX_NODES, "invalid nodes count")
    by_id = {}
    tool_ids = set()
    for n in nodes:
        exact(n, "id tool_id tool_sha256 capabilities")
        nid = identifier(n["id"])
        tid = identifier(n["tool_id"])
        require(nid.startswith(cluster_id + ".") and nid not in by_id, "invalid or duplicate stable node ID")
        require(tid in TOOLS, "unknown tool adapter")
        require(digest(n["tool_sha256"]) == sha(TOOLS[tid]), "tool descriptor pin mismatch")
        require(n["capabilities"] == [] and type(n["capabilities"]) is list, "capabilities exceed host policy")
        by_id[nid] = n
        tool_ids.add(tid)
    exact(trust, "mode manifest_sha256 public_key")
    pin = sha(body)
    require(digest(trust["manifest_sha256"]) == pin, "manifest pin mismatch")
    require(type(grants) is list and len(grants) <= len(TOOLS)
            and all(type(g) is str and g in TOOLS for g in grants)
            and len(set(grants)) == len(grants) and set(grants) == tool_ids, "explicit exact tool grants required")
    sig = manifest["signature"]
    if trust["mode"] == "unsigned-local-pinned":
        require(sig is None and trust["public_key"] is None, "unsigned trust cannot bypass signature")
    elif trust["mode"] == "ed25519-pinned":
        exact(sig, "algorithm value")
        require(sig["algorithm"] == "ed25519" and type(sig["value"]) is str
                and SIGNATURE.fullmatch(sig["value"]) is not None, "invalid signature format")
        public = digest(trust["public_key"])
        try:
            from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
            from cryptography.exceptions import InvalidSignature
        except ImportError as exc:
            raise ValueError("Ed25519 backend unavailable; HOLD") from exc
        try:
            Ed25519PublicKey.from_public_bytes(bytes.fromhex(public)).verify(
                bytes.fromhex(sig["value"]), SIGN_DOMAIN + canonical(body))
        except (InvalidSignature, ValueError) as exc:
            raise ValueError("signature verification failed") from exc
    else:
        raise ValueError("explicit trust policy required")
    edges = body["edges"]
    require(type(edges) is list and len(edges) == len(nodes)-1, "v1 requires one connected linear pipeline")
    outgoing = {}
    incoming = set()
    for e in edges:
        exact(e, "from to")
        a, b = identifier(e["from"]), identifier(e["to"])
        require(a in by_id and b in by_id and a != b and a not in outgoing and b not in incoming,
                "invalid or branching edge")
        require(TOOLS[by_id[a]["tool_id"]]["output"] == TOOLS[by_id[b]["tool_id"]]["input"], "incompatible ports")
        outgoing[a] = b
        incoming.add(b)
    starts = sorted(set(by_id)-incoming)
    require(len(starts) == 1, "cyclic or disconnected graph")
    order = []
    current = starts[0]
    while current is not None:
        require(current not in order, "cyclic graph")
        order.append(current)
        current = outgoing.get(current)
    require(len(order) == len(nodes), "disconnected graph")
    result = {"node": NODE, "cluster_id": cluster_id, "manifest_sha256": pin,
              "trust": trust["mode"], "verified_signature": trust["mode"] == "ed25519-pinned",
              "node_ids": order, "nodes": [by_id[n] for n in order],
              "edges": [{"from": a, "to": outgoing[a]} for a in order if a in outgoing],
              "grants": sorted(tool_ids), "capabilities": [], "extra_llm_calls": 0}
    result["result_sha256"] = sha(result)
    return result


def graph_sha(result, active):
    return sha({"nodes": result["nodes"] if active else [], "edges": result["edges"] if active else []})


def lifecycle_receipt(result, action):
    require(action in ("attach", "detach", "reuse"), "unknown lifecycle action")
    return {"action": action, "cluster_id": result["cluster_id"],
            "manifest_sha256": result["manifest_sha256"], "node_ids": result["node_ids"],
            "edges": result["edges"],
            "before_graph_sha256": graph_sha(result, action == "detach"),
            "after_graph_sha256": graph_sha(result, action != "detach")}


def verify_lifecycle(data):
    exact(data, "manifest trust grants receipts")
    result = validate(data["manifest"], data["trust"], data["grants"])
    receipts = data["receipts"]
    require(type(receipts) is list and len(receipts) == 3, "exact lifecycle receipts required")
    expected = [lifecycle_receipt(result, a) for a in ("attach", "detach", "reuse")]
    require(receipts == expected, "lifecycle topology or identity mismatch")
    out = {"node": VERIFY, "cluster_id": result["cluster_id"], "manifest_sha256": result["manifest_sha256"],
           "graph_sha256": graph_sha(result, True), "receipt_sha256": sha(receipts),
           "structural_lifecycle_verified": True, "reuse_identity_verified": True,
           "evidence_scope": "caller-supplied structural receipts; no runtime attestation",
           "extra_llm_calls": 0}
    out["result_sha256"] = sha(out)
    return out


def describe(node_id):
    require(node_id in IDS, "unknown node")
    return {"id": node_id, "description": IDS[node_id], "advisory_only": True,
            "capabilities": {"file": False, "network": False, "process": False}}


def run(node_id, data):
    require(node_id in IDS, "unknown node")
    if node_id == VERIFY:
        return verify_lifecycle(data)
    exact(data, "manifest trust grants")
    return validate(data["manifest"], data["trust"], data["grants"])
