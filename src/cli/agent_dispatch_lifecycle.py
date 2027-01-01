"""Advisory only. Supplied attestations cannot prove process identity or reserve slots.
Task events bind evidence_sha256 to the sealed DAG receipt_sha256. Revalidate
before dispatch. Reviewer repair is greedy and does not optimize batch size.
"""
from collections import Counter

if __package__:
    from . import agent_execution_dag as dag
else:
    import agent_execution_dag as dag

NODE = "agent.dispatch_lifecycle.v1"
IDS = {NODE: "Event-gated DAG proposals with distinct reviewers"}
EVENTS = {"job_completed": "completed", "job_failed": "failed", "handoff": "failed"}
UNROUTED = "no_verified_model_or_shared_capacity"


def describe(node_id):
    dag.req(node_id == NODE)
    return {"id": NODE, "description": IDS[NODE], "advisory_only": True}


def bounded(value):
    # Bound even opaque catalog metadata before recursive normalization/hashing.
    budget = 500000

    def visit(x, depth):
        nonlocal budget
        budget -= 1
        dag.req(depth <= 16 and budget >= 0)
        if type(x) in (list, dict):
            dag.req(len(x) <= 512)
            for key in x:
                if type(x) is dict:
                    dag.req(type(key) is str and len(key) <= 128)
                    visit(x[key], depth + 1)
                else:
                    visit(key, depth + 1)
        elif type(x) is str:
            dag.req(len(x) <= 512)
        else:
            dag.req(x is None or type(x) in (bool, int, float))

    visit(value, 0)
    return dag.normalize_numbers(value)


def validate_roles(raw, tasks):
    roles = {}
    for row in dag.arr(raw, 128):
        dag.exact(row, "task_id role review_of")
        k = dag.token(row["task_id"])
        dag.req(k in tasks and k not in roles)
        dag.req(row["role"] in ("author", "reviewer", "other"))
        if row["role"] == "reviewer":
            dag.req(dag.token(row["review_of"]) in tasks[k]["deps"])
        else:
            dag.req(row["review_of"] is None)
        roles[k] = row
    dag.req(roles.keys() == tasks.keys())
    for row in roles.values():
        author = row["review_of"]
        if author:
            dag.req(author in roles and roles[author]["role"] == "author")
    return roles


def gate(event, d, ledger, states):
    fields = "kind observed_at verified evidence_sha256"
    dag.exact(event, fields + (" task_id" if "task_id" in event else ""))
    kind = dag.token(event["kind"])
    at = dag.integer(event["observed_at"], 0, d["as_of"])
    proof = dag.dig(event["evidence_sha256"])
    verified = dag.flag(event["verified"])
    if kind in EVENTS:
        k = dag.token(event.get("task_id"))
        r = ledger.get(k)
        if not (r and r["verified"] and r["status"] == EVENTS[kind]
                and r["observed_at"] == at and r["receipt_sha256"] == proof
                and states[k]["state"] != "BLOCKED"):
            return "HOLD", "event_receipt_mismatch"
    else:
        dag.req(kind in ("initial", "quota_reset") and event.get("task_id") is None)
    if not verified:
        return "HOLD", "unverified_event"
    # A delayed/replayed event cannot lower the refresh floor after a newer terminal transition.
    at=max([at]+[r["observed_at"] for r in ledger.values() if r["status"] in ("completed","failed")])
    catalog = d["catalog"]
    stamp = catalog["as_of"]
    if stamp < at or d["as_of"] - stamp > 300000:
        return "REFRESH_REQUIRED", "catalog_refresh_required"
    for row in catalog["providers"]:
        snap = row["current_catalog"]
        if snap is None or not at <= dag.integer(snap["observed_at"]) <= stamp:
            return "REFRESH_REQUIRED", "provider_refresh_required"
        if any(not at <= q["observed_at"] <= stamp for q in snap["quotas"]):
            return "REFRESH_REQUIRED", "quota_refresh_required"
    if any(not at <= a["observed_at"] <= d["as_of"] for a in d["availability"]):
        return "REFRESH_REQUIRED", "availability_refresh_required"
    return None, None


def route_key(row):
    return row["provider"], row["model_id"]


def repair(d, k, excluded, accepted, models, graph):
    # Isolate one ready task by masking other tasks' capability requirements.
    # Keep all receipts and dependencies. Deduct only proposals kept in this
    # batch from the input ceilings; the DAG accounts for real active receipts.
    used = Counter(map(route_key, accepted))
    shared = Counter(g for key in map(route_key, accepted) for g in models[key]["groups"])
    caps = {cap for a in d["availability"] for cap in a["capabilities"]}
    mask = next(f"disabled{i}" for i in range(len(caps) + 1) if f"disabled{i}" not in caps)
    shadow = dict(d,
        tasks=[t if t["id"] == k else dict(t, capabilities=[mask]) for t in d["tasks"]],
        availability=[dict(a, max_parallel=max(0, a["max_parallel"] - used[route_key(a)]))
                      for a in d["availability"] if a["model_id"] not in excluded],
        capacity=[dict(c, concurrency_limit=max(0, c["concurrency_limit"] -
                       shared[c["provider"], c["group_id"]])) for c in d["capacity"]])
    for job in dag.run(dag.NODE, shadow)["ready_batch"]:
        if job["task_id"] == k and job["model_id"] not in excluded:
            job.pop("dispatch_key")
            job["graph_sha256"] = graph
            job["dispatch_key"] = dag.sha(job)
            return job
    return None


def explain(d, task, failed, excluded, models, groups, used, shared):
    limits = {(c["provider"], c["group_id"]): c for c in d["capacity"]}
    reasons = set()
    for a in d["availability"]:
        key = route_key(a)
        p, mid = key
        if p not in task["allowed_providers"] or (failed and p == failed["provider"]):
            continue
        model = models[key]
        if mid in excluded:
            reasons.add("reviewer_model_collision")
        elif not model["eligible"] or not a["verified"] or d["as_of"] - a["observed_at"] not in range(300001):
            reasons.add("unverified_or_exhausted")
        elif not set(task["capabilities"]).issubset(a["capabilities"]):
            reasons.add("missing_capability")
        elif used[key] >= a["max_parallel"]:
            reasons.add("model_capacity")
        elif any(g not in limits or limits[g]["quota_evidence_sha256"] != groups[g]["evidence_sha256"]
                 for g in model["groups"]):
            reasons.add("unverified_capacity")
        elif any(shared[g] >= limits[g]["concurrency_limit"] for g in model["groups"]):
            reasons.add("shared_capacity")
        else:
            reasons.add("idle_eligible")
    return sorted(reasons or {"no_available_route"})


def run(node_id, data):
    dag.req(node_id == NODE)
    dag.exact(data, "dag_input event roles")
    data = bounded(data)
    d = data["dag_input"]
    try:
        base = dag.run(dag.NODE, d)
        models, groups = dag.normalized_catalog(d["catalog"], d["as_of"])
        tasks = {t["id"]: t for t in d["tasks"]}
        roles = validate_roles(data["roles"], tasks)
        states = {s["id"]: s for s in base["tasks"]}
        ledger = {}
        for raw in dag.arr(d["receipts"], 128):
            r = dag.receipt_body(raw)
            k = dag.token(r["task_id"])
            dag.req(k in tasks and k not in ledger)
            ledger[k] = r
        status, reason = gate(data["event"], d, ledger, states)
    except (KeyError, TypeError) as error:
        raise ValueError("invalid lifecycle evidence") from error
    if base["reason"]:
        status, reason = "HOLD", base["reason"]

    def exclusion(k):
        author = roles[k]["review_of"]
        if author and states[author]["state"] == "COMPLETED":
            author_key=route_key(ledger[author]);author_model=models[author_key]
            return {author_key[1]}|{key[1] for key,m in models.items() if m["route"]==author_model["route"]}
        return set()

    active = [r for r in ledger.values() if r["status"] in ("assigned", "running", "unknown")]
    if not base["reason"]:
        for k, r in ledger.items():
            if r["model_id"] in exclusion(k) and r["status"] != "failed":
                status, reason = "HOLD", "existing_reviewer_model_collision"

    batch, pending = [], []
    proposed = {j["task_id"]: j for j in base["ready_batch"]}
    for k, row in states.items():
        if row["state"] != "READY" and row["reason"] != UNROUTED:
            continue
        job = proposed.get(k)
        if status:
            row.update(state="HOLD", reason=reason)
        elif job and job["model_id"] not in exclusion(k):
            batch.append(job)
        else:
            pending.append(k)
    # Repair collisions first, then reconsider work freed by rejected proposals.
    replan = any(key in proposed for key in pending)
    for k in sorted(pending, key=lambda key: key not in proposed):
        row = states[k]
        job = None
        if replan:
            job = repair(d, k, exclusion(k), batch, models, base["graph_sha256"])
        if job:
            batch.append(job)
            row.update(state="READY", reason="distinct_reviewer" if exclusion(k) else "eligible_after_replan")
        else:
            row.update(state="HOLD", reason=UNROUTED)

    idle = []
    if not status:
        used = Counter(map(route_key, active + batch))
        shared = Counter(g for key in used.elements() for g in models[key]["groups"])
        for k in pending:
            row = states[k]
            if row["state"] == "READY":
                continue
            if any(not models[route_key(r)]["groups"] for r in active):
                reasons = ["unverified_active_capacity"]
            else:
                reasons = explain(d, tasks[k], ledger.get(k), exclusion(k), models, groups, used, shared)
            row.update(reason=reasons[0], blockers=reasons)
            if "idle_eligible" in reasons:
                idle.append(k)
        if batch:
            status = "DISPATCH_REQUIRED"
        elif any(s["state"] in ("FAILED", "BLOCKED", "HOLD") for s in states.values()):
            status = "HOLD"
        else:
            status = "NO_READY_WORK"
    out = dict(node=NODE, as_of=d["as_of"], status=status, reason=reason,
               event=data["event"], graph_sha256=base["graph_sha256"],
               catalog_sha256=base["catalog_sha256"], tasks=base["tasks"],
               ready_batch=batch, idle_eligible_tasks=idle, advisory_only=True,
               dispatch_authorized=False, external_actions=0, extra_llm_calls=0)
    out["result_sha256"] = dag.sha(out)
    return out
