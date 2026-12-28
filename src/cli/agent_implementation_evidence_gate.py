"""Offline gate for caller-supplied implementation evidence."""

import hashlib
import json
import math
import re

NODE = "agent.implementation_evidence_gate.v1"
CAT = "agent.catalog_refresh_diff.v1"
DAG = "agent.execution_dag.v1"
IDS = {NODE: NODE}
MAX_INT = (1 << 53) - 1
FRESH_MS = 300_000
TOKEN = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]{0,127}", re.ASCII)
PART = re.compile(r"[A-Za-z0-9_.-]{1,255}", re.ASCII)
HEX = re.compile(r"[0-9a-f]{64}", re.ASCII)


class Hold(ValueError):
    pass


def need(ok, reason):
    if not ok:
        raise Hold(reason)


def normalize(x, depth=0, budget=None):
    if budget is None:
        budget = [100_000]
    budget[0] -= 1
    need(depth <= 32 and budget[0] >= 0, "INPUT_LIMIT")
    t = type(x)
    if x is None or t is bool:
        return x
    if t is str:
        need(len(x) <= 4096, "INPUT_LIMIT")
        x.encode("utf-8")
        return x
    if t in (int, float):
        need(t is int or (math.isfinite(x) and x.is_integer()), "INVALID_NUMBER")
        need(abs(x) <= MAX_INT, "INVALID_NUMBER")
        return int(x)
    if t is list:
        need(len(x) <= 4096, "INPUT_LIMIT")
        return [normalize(v, depth + 1, budget) for v in x]
    need(t is dict and len(x) <= 256, "INVALID_OBJECT")
    for k in x:
        need(type(k) is str and len(k) <= 256, "INVALID_KEY")
        k.encode("utf-8")
    return {k: normalize(v, depth + 1, budget) for k, v in x.items()}


def digest(x):
    raw = json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
                     allow_nan=False).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def fields(x, names, exact=True):
    keys = set(names.split())
    need(type(x) is dict and keys <= x.keys() and (not exact or keys == x.keys()),
         "INVALID_SCHEMA")


def sha(x):
    need(type(x) is str and HEX.fullmatch(x), "INVALID_SHA256")
    return x


def seal(x, key):
    need(sha(x[key]) == digest({k: v for k, v in x.items() if k != key}),
         "SEAL_MISMATCH")


def path(x):
    need(type(x) is str and len(x) <= 1024 and
         all(PART.fullmatch(p) and p not in (".", "..") and not p.endswith(".")
             and p.split(".")[0].lower() not in {"con","nul","aux","prn",*[f"com{i}" for i in range(1,10)],*[f"lpt{i}" for i in range(1,10)]} for p in x.split("/")),
         "INVALID_PATH")
    return x


def token(x):
    need(type(x) is str and TOKEN.fullmatch(x), "INVALID_ID")
    return x


def rows(x):
    need(type(x) is list, "INVALID_LIST")
    return x


def unique(values):
    result = set(values)
    need(len(result) == len(values), "DUPLICATE_ID")
    return result


def indexed(items, key, validate=token):
    result = {}
    for row in rows(items):
        fields(row, key, False)
        value = validate(row[key])
        need(value not in result, "DUPLICATE_ID")
        result[value] = row
    return result


def integer(x):
    need(type(x) is int and x >= 0, "INVALID_INTEGER")
    return x


def fresh(x, now):
    need(0 <= now - integer(x) <= FRESH_MS, "STALE_OR_FUTURE")


def flags(row, names):
    need(all(row[k] is True for k in names.split()), "REQUIRED_FLAG_UNCONFIRMED")


def gate(d):
    fields(d, "as_of catalog dag assignment provider_receipt applied_patch independent_test")
    now = integer(d["as_of"])
    a = d["assignment"]
    fields(a, "task_id task_kind intent provider model_id source_sha256 dispatch_key "
              "allowed_paths authorized assigned_at reservation_groups reservation_sha256")
    for k in ("task_id", "task_kind", "intent", "provider", "dispatch_key"):
        token(a[k])
    if a["provider"] == "root-manual":
        raise Hold("ROOT_MANUAL")
    path(a["model_id"])
    sha(a["source_sha256"]); sha(a["dispatch_key"])
    if a["intent"] == "review":
        raise Hold("REVIEW_ONLY")
    need(a["task_kind"] == "coding" and a["intent"] == "implementation",
         "UNSUPPORTED_ASSIGNMENT")
    flags(a, "authorized")
    fresh(a["assigned_at"], now)
    allowed = unique([path(p) for p in rows(a["allowed_paths"])])
    need(allowed and len({p.casefold() for p in allowed}) == len(allowed), "PATH_SCOPE_INVALID")
    sha(a["reservation_sha256"])

    c, dag = d["catalog"], d["dag"]
    for obj, node, extra in ((c, CAT, "providers"), (dag, DAG, "catalog_sha256 ready_batch")):
        fields(obj, "node as_of result_sha256 " + extra, False)
        need(obj["node"] == node, "WRONG_NODE")
        seal(obj, "result_sha256")
        fresh(obj["as_of"], now)
    need(dag["catalog_sha256"] == c["result_sha256"], "DAG_CATALOG_MISMATCH")
    need(dag.get("status") == "READY_BATCH" and dag.get("advisory_only") is True and dag.get("dispatch_authorized") is False, "DAG_NOT_READY")
    proposal = indexed(dag["ready_batch"], "task_id").get(a["task_id"])
    fields(proposal, "task_id provider model_id source_sha256 dispatch_key", False)
    seal(proposal, "dispatch_key")
    for k in a.keys() & proposal.keys():
        need(digest(a[k]) == digest(proposal[k]), "PROPOSAL_MISMATCH")

    catalogs = {}
    for row in rows(c["providers"]):
        fields(row, "current_catalog current_catalog_sha256", False)
        cur = row["current_catalog"]
        fields(cur, "provider observed_at catalog_complete source_verified authenticated "
                    "overage_disabled models quotas", False)
        provider = token(cur["provider"])
        need(row.get("provider", provider) == provider, "PROVIDER_MISMATCH")
        need(provider not in catalogs, "DUPLICATE_PROVIDER")
        need(sha(row["current_catalog_sha256"]) == digest(cur), "CATALOG_HASH_MISMATCH")
        catalogs[provider] = cur
    need(a["provider"] in catalogs, "UNKNOWN_PROVIDER")
    cur = catalogs[a["provider"]]
    fresh(cur["observed_at"], now)
    flags(cur, "catalog_complete source_verified authenticated overage_disabled")
    model = indexed(cur["models"], "id", path).get(a["model_id"])
    fields(model, "id route_verified listed status quota_group_ids", False)
    flags(model, "route_verified listed")
    need(model["status"] == "ELIGIBLE_REVIEW_ONLY", "MODEL_INELIGIBLE")
    groups = unique([token(g) for g in rows(model["quota_group_ids"])])
    reservations = indexed(a["reservation_groups"], "group_id")
    need(groups and groups == reservations.keys(), "RESERVATION_GROUP_MISMATCH")
    quotas = indexed(cur["quotas"], "group_id")
    for g in sorted(groups):
        r = reservations[g]
        fields(r, "group_id quota_evidence_sha256")
        q = quotas.get(g)
        fields(q, "group_id observed_at remaining_bp evidence_sha256 verified fresh", False)
        fresh(q["observed_at"], now)
        flags(q, "verified fresh")
        need(0 < integer(q["remaining_bp"]) <= 10000, "QUOTA_UNAVAILABLE")
        need(sha(q["evidence_sha256"]) == sha(r["quota_evidence_sha256"]),
             "QUOTA_EVIDENCE_MISMATCH")

    r = d["provider_receipt"]
    fields(r, "task_id provider model_id intent status completed verified output_sha256 "
              "emitted_patch_sha256 source_sha256 dispatch_key overage_disabled observed_at "
              "receipt_sha256")
    seal(r, "receipt_sha256")
    need(all(r[k] == a[k] for k in ("task_id", "provider", "model_id", "intent",
                                     "source_sha256", "dispatch_key")), "RECEIPT_MISASSIGNED")
    need(r["status"] == "SUCCESS", "PROVIDER_UNSUCCESSFUL")
    flags(r, "completed verified overage_disabled")
    sha(r["output_sha256"])
    fresh(r["observed_at"], now)
    need(r["observed_at"] >= a["assigned_at"], "COMPLETION_PRECEDES_ASSIGNMENT")

    p = d["applied_patch"]
    fields(p, "diff_sha256 model_patch_sha256 changes applied verified receipt_sha256")
    seal(p, "receipt_sha256")
    flags(p, "applied verified")
    diff = sha(r["emitted_patch_sha256"])
    need(diff == p["diff_sha256"] == p["model_patch_sha256"], "PATCH_MISMATCH")
    changes = indexed(p["changes"], "path", path)
    need(changes, "EMPTY_PATCH")
    need(changes.keys() <= allowed and len({p.casefold() for p in changes}) == len(changes), "PATH_OUT_OF_SCOPE")
    for change in changes.values():
        fields(change, "path before_sha256 after_sha256")
        for k in ("before_sha256", "after_sha256"):
            if change[k] is not None:
                sha(change[k])
        need(change["before_sha256"] != change["after_sha256"], "EMPTY_CHANGE")

    t = d["independent_test"]
    fields(t, "status verified independent reviewer observed_at tested_diff_sha256 "
              "tested_changes_sha256 tests_passed tests_failed receipt_sha256")
    seal(t, "receipt_sha256")
    flags(t, "verified independent")
    token(t["reviewer"])
    need(t["reviewer"] not in (a["provider"], a["model_id"]), "NOT_INDEPENDENT")
    need(t["status"] == "PASS" and integer(t["tests_passed"]) >= 1
         and integer(t["tests_failed"]) == 0, "TESTS_NOT_PASSING")
    fresh(t["observed_at"], now)
    need(t["observed_at"] > r["observed_at"], "TEST_NOT_AFTER_COMPLETION")
    need(t["tested_diff_sha256"] == diff and t["tested_changes_sha256"] == digest(p["changes"]),
         "TEST_TARGET_MISMATCH")


def describe(node_id):
    if node_id != NODE:
        raise KeyError(node_id)
    return {"id": NODE, "description": "Check caller-supplied CLI implementation evidence.", "advisory_only": True}


def run(node_id, data):
    describe(node_id)
    reason = None
    label = "HOLD"
    if type(data) is dict and type(data.get("assignment")) is dict:
        a = data["assignment"]
        if a.get("provider") == "root-manual":
            label = "root_manual"
        elif a.get("intent") == "review":
            label = "review_only"
    normalized = None
    evidence_sha256 = None
    verified_evidence = None
    try:
        normalized = normalize(data)
        evidence_sha256 = digest(normalized)
        gate(normalized)
        verified_evidence = {
            "catalog_sha256": normalized["catalog"]["result_sha256"],
            "dag_sha256": normalized["dag"]["result_sha256"],
            "provider_receipt_sha256": normalized["provider_receipt"]["receipt_sha256"],
            "applied_diff_sha256": normalized["applied_patch"]["diff_sha256"],
            "independent_test_receipt_sha256": normalized["independent_test"]["receipt_sha256"],
        }
        label = "CLI_IMPLEMENTATION_VERIFIED"
    except Hold as exc:
        reason = str(exc)
    except UnicodeError:
        reason = "INVALID_UTF8"
    result = {
        "node": NODE,
        "status": "HOLD" if reason else "CLI_IMPLEMENTATION_VERIFIED",
        "label": label,
        "reason_codes": [reason] if reason else [],
        "verified_cli_implementation": reason is None,
        "evidence_sha256": evidence_sha256,
        "verified_evidence": verified_evidence,
        "next_action": {"route": DAG if reason else None, "advisory_only": True, "retry_authorized": False},
        "extra_llm_calls": 0,
        "external_actions": 0,
        "evidence_scope": "Caller-supplied attestations only. Execution and actual quota "
                          "reservation are unauthenticated.",
    }
    result["result_sha256"] = digest(result)
    return result
