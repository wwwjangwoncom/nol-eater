"""Pure, advisory routing over caller-attested evidence (no probes or dispatch)."""
import hashlib
import json
import re

NODE = "agent.cli_route.v1"
IDS = {NODE: "Select a validated NOL node, direct Dot, official CLI, or HOLD"}
PROVIDERS = ("codex", "claude", "antigravity", "gemini")
KINDS = ("NOL_NODE", "DIRECT_DOT", "OFFICIAL_CLI")
MAX_SECONDS = 3600
COMMON = {"tested", "authorized", "zero_cost", "capabilities", "permissions", "evidence"}
FIELDS = {
    "NOL_NODE": COMMON | {"id", "validated"},
    "DIRECT_DOT": COMMON | {"safe", "tools"},
    "OFFICIAL_CLI": COMMON | {"id", "official", "installed", "authenticated", "quota_sufficient"},
}
FLAGS = {"tested", "authorized", "zero_cost", "validated", "safe", "official",
         "installed", "authenticated", "quota_sufficient"}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def shape(value, keys, optional=()):
    require(isinstance(value, dict) and set(keys) <= value.keys()
            and set(value) <= set(keys) | set(optional), "Unexpected or missing fields")


def identifier(value):
    return isinstance(value, str) and re.fullmatch(r"[a-z][a-z0-9_.-]{0,119}", value) is not None


def labels(value):
    require(isinstance(value, list) and len(value) <= 64 and all(map(identifier, value)),
            "Expected bounded capability, tool or permission identifiers")
    require(len(set(value)) == len(value), "Duplicate identifier")
    return set(value)


def integer(value, low, high):
    return (type(value) in (int, float) and low <= value <= high
            and (type(value) is int or value.is_integer()))


def evidence_reasons(evidence, as_of, max_age):
    if evidence is None:
        return ["EVIDENCE_UNKNOWN"]
    shape(evidence, {"checked_at", "verified", "sha256"})
    require(evidence["verified"] is None or type(evidence["verified"]) is bool,
            "Evidence verification must be true, false or null")
    require(integer(evidence["checked_at"], 0, 2**53 - 1), "Invalid evidence time")
    digest = evidence["sha256"]
    require(isinstance(digest, str) and re.fullmatch(r"[0-9a-f]{64}", digest)
            is not None, "Evidence SHA-256 must be lowercase hexadecimal")
    if evidence["verified"] is not True:
        return ["EVIDENCE_UNVERIFIED"]
    age = as_of - evidence["checked_at"]
    return ["EVIDENCE_FROM_FUTURE"] if age < 0 else (["EVIDENCE_STALE"] if age > max_age else [])


def ranking(value, allowed):
    if value is None:
        return []
    labels(value)
    if allowed is not None:
        require(set(value) <= set(allowed), "Unknown priority target")
    return value


def choose(data):
    shape(data, {"task", "as_of", "max_age_seconds", "catalog", "dot", "clis"}, {"priorities"})
    as_of = data["as_of"]
    max_age = data["max_age_seconds"]
    require(integer(as_of, 0, 2**53-1) and integer(max_age, 1, MAX_SECONDS), "Invalid routing clock")
    task = data["task"]
    shape(task, {"simple", "safe", "authorized", "required_capabilities",
                 "required_tools", "granted_permissions"})
    for field in ("simple", "safe", "authorized"):
        require(task[field] is None or type(task[field]) is bool, "Task status must be true, false or null")
    capabilities = labels(task["required_capabilities"])
    required_tools = labels(task["required_tools"])
    permissions = labels(task["granted_permissions"])
    priorities = data.get("priorities", {})
    shape(priorities, set(), {"catalog", "clis"})
    pc = ranking(priorities.get("catalog"), None)
    pp = ranking(priorities.get("clis", list(PROVIDERS)), PROVIDERS)
    require(isinstance(data["catalog"], list) and len(data["catalog"]) <= 64
            and isinstance(data["clis"], list) and len(data["clis"]) <= len(PROVIDERS),
            "Invalid candidate array")
    blocked = [f"TASK_{key.upper()}_NOT_CONFIRMED" for key in ("safe", "authorized") if task[key] is not True]
    entries = []
    seen = set()

    def add(kind, item):
        shape(item, FIELDS[kind], {"tools"} if kind != "DIRECT_DOT" else ())
        ident = item.get("id", "dot")
        require(identifier(ident) and (kind != "OFFICIAL_CLI" or ident in PROVIDERS)
                and (kind != "NOL_NODE" or (ident.endswith(".v1") and "." in ident[:-3])),
                "Invalid node or official provider identifier")
        require((kind, ident) not in seen, "Duplicate routing candidate")
        seen.add((kind, ident))
        missing_caps = sorted(capabilities - labels(item["capabilities"]))
        missing_tools = sorted(required_tools - labels(item.get("tools", [])))
        missing_grants = sorted(labels(item["permissions"]) - permissions)
        reasons = list(blocked)
        reasons.extend(evidence_reasons(item["evidence"], as_of, max_age))
        for flag in sorted(FLAGS & item.keys()):
            value = item[flag]
            require(value is None or type(value) is bool, "Candidate status must be true, false or null")
            if value is not True:
                reasons.append(flag.upper() + ("_UNKNOWN" if value is None else "_FAILED"))
        if kind == "NOL_NODE" and ident == NODE:
            reasons.append("SELF_ROUTING_FORBIDDEN")
        if missing_caps:
            reasons.append("CAPABILITY_NOT_COVERED")
        if missing_tools:
            reasons.append("TOOL_NOT_COVERED")
        if missing_grants:
            reasons.append("PERMISSION_NOT_GRANTED")
        entries.append({
            "route": kind, "target": ident, "eligible": not reasons,
            "reasons": reasons or ["REQUIREMENTS_CONFIRMED"], "missing_capabilities": missing_caps,
            "missing_tools": missing_tools, "missing_permissions": missing_grants,
        })

    for item in data["catalog"]:
        add("NOL_NODE", item)
    if data["dot"] is not None:
        add("DIRECT_DOT", data["dot"])
    for item in data["clis"]:
        add("OFFICIAL_CLI", item)

    def order(item):
        kind, ident = item["route"], item["target"]
        phase = (0 if kind == "NOL_NODE" else
                 1 if kind == "DIRECT_DOT" and task["simple"] is True else
                 2 if kind == "OFFICIAL_CLI" else 3)
        pref = pc if kind == "NOL_NODE" else pp
        return (phase, pref.index(ident) if ident in pref else len(pref), ident)

    entries.sort(key=order)
    valid = [e for e in entries if e["eligible"]]
    chosen = valid[0] if valid else None
    fallback = valid[1] if len(valid) > 1 else None
    route = chosen["route"] if chosen else "HOLD"
    reasons = {
        "NOL_NODE": ["VALIDATED_NOL_NODE_MATCH", "NO_CLI_NEEDED"],
        "DIRECT_DOT": ["DOT_CONFIRMED_SAFE_CAPABLE_AUTHORIZED", "NO_CLI_NEEDED"],
        "OFFICIAL_CLI": ["OFFICIAL_CLI_PASSED_CAPABILITY_COST_QUOTA_AND_PERMISSION_GATES"],
        "HOLD": blocked or ["NO_VERIFIED_ELIGIBLE_CANDIDATE"],
    }[route]
    result = {
        "route": route, "selected": chosen["target"] if chosen else None,
        "reasons": reasons, "alternatives": [e for e in entries if e is not chosen],
        "next_fallback": {"route": fallback["route"], "target": fallback["target"]}
            if fallback else {"route": "HOLD", "target": None,
                              "action": "Refresh trusted evidence or obtain missing authorization."},
        "evidence_scope": "caller-supplied attestations; no independent runtime checks",
        "advisory_only": True, "external_actions": 0, "extra_llm_calls": 0,
    }
    packed = json.dumps(result, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return {**result, "result_sha256": hashlib.sha256(packed.encode("ascii")).hexdigest()}


def run(node_id, data):
    if node_id != NODE:
        raise KeyError(node_id)
    return choose(data)


def describe(node_id):
    return {"id": node_id, "name": "Agent CLI routing", "description": IDS[node_id],
            "version": "1.0.0", "universe": "NOL offline automation",
            "ports": {"input": "object", "output": "object"},
            "contracts": {"input": "bounded supplied routing evidence",
                          "output": "deterministic advisory route JSON"},
            "capabilities": dict.fromkeys(("file", "network", "env", "time", "random", "state"), False),
            "backend": "python-stdlib", "extra_llm_calls": 0}
