"""Pure advisory geometric DAG scheduling with existing normalized catalog semantics.

Explicit capacity is a caller-approved concurrency ceiling, NOT an estimate of
remaining model tokens. This node does not reserve a real provider slot, invoke
models, execute tools, or authenticate supplied evidence.
"""
import hashlib,json,re
NODE="agent.execution_dag.v1"
IDS={NODE:"Deterministic dependency DAG readiness, shared-capacity routing, safe handover"}
HEX=re.compile(r"[0-9a-f]{64}\Z")
TOKEN=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
PROVIDERS=("antigravity","codex","claude","gemini")
MAX=2**53-1
def req(v,msg="invalid execution DAG evidence"):
    if not v:raise ValueError(msg)
def exact(x,k):req(type(x) is dict and set(x)==set(k.split()))
def arr(x,n):req(type(x) is list and len(x)<=n);return x
def token(x):req(type(x) is str and TOKEN.fullmatch(x) is not None);return x
def dig(x):req(type(x) is str and HEX.fullmatch(x) is not None);return x
def integer(x,lo=0,hi=MAX):
    req(type(x) in (int,float) and lo<=x<=hi and int(x)==x)
    return int(x)
def normalize_numbers(x):
    # The existing CLI parses JSON numbers as floats. Canonicalize exact safe
    # integers before checking sealed upstream receipts; booleans stay booleans.
    if type(x) in (int,float):return integer(x,-MAX,MAX)
    if type(x) is dict:return {k:normalize_numbers(v) for k,v in x.items()}
    if type(x) is list:return [normalize_numbers(v) for v in x]
    return x
def flag(x):req(type(x) is bool);return x
def sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def unique(v,n,fn=token):
    a=[fn(x) for x in arr(v,n)];req(len(a)==len(set(a)));return sorted(a)
def provider(x):req(x in PROVIDERS);return x
def sealed(x,field):
    req(type(x) is dict and dig(x[field])==sha({k:v for k,v in x.items() if k!=field}),"receipt hash mismatch")
    return x
def normalized_catalog(c,now):
    exact(c,"node as_of providers advisory_only external_actions extra_llm_calls evidence_scope quota_accounting result_sha256")
    sealed(c,"result_sha256");req(c["node"]=="agent.catalog_refresh_diff.v1" and c["advisory_only"] is True and c["external_actions"]==0 and c["extra_llm_calls"]==0)
    t=integer(c["as_of"]);req(t<=now)
    rows={};groups={};seen=set()
    for row in arr(c["providers"],4):
        exact(row,"provider comparison_status added_ids removed_ids changed_models binary_changed version_changed current_catalog current_catalog_sha256")
        p=provider(row["provider"]);req(p not in seen);seen.add(p);d=row["current_catalog"]
        if d is None:continue
        exact(d,"provider source observed_at binary_version binary_sha256 source_sha256 catalog_complete source_verified authenticated overage_disabled models quotas")
        req(d["provider"]==p and dig(row["current_catalog_sha256"])==sha(d))
        valid=(d["catalog_complete"] is True and d["source_verified"] is True and d["authenticated"] is True and d["overage_disabled"] is True and 0<=now-integer(d["observed_at"])<=600000 and now-t<=300000)
        for q in arr(d["quotas"],64):
            exact(q,"group_id observed_at remaining_bp evidence_sha256 verified fresh")
            g=(p,token(q["group_id"]));req(g not in groups);at=integer(q["observed_at"])
            bp=q["remaining_bp"];bp=None if bp is None else integer(bp,0,10000)
            ev=q["evidence_sha256"];ev=None if ev is None else dig(ev)
            groups[g]={"valid":q["verified"] is True and q["fresh"] is True and 0<=now-at<=300000 and bp is not None and bp>0 and ev is not None,"evidence_sha256":ev}
        for m in arr(d["models"],256):
            exact(m,"id route_id efforts default_effort listed route_verified quota_group_ids status reasons")
            mid=token(m["id"]);key=(p,mid);req(key not in rows)
            group_ids=[(p,g) for g in unique(m["quota_group_ids"],32)]
            rows[key]={"eligible":valid and m["listed"] is True and m["route_verified"] is True and m["status"]=="ELIGIBLE_REVIEW_ONLY" and bool(group_ids)
                       and all(g in groups and groups[g]["valid"] for g in group_ids),
                       "groups":group_ids,"route":token(m["route_id"])}
    return rows,groups
def receipt_body(r):
    exact(r,"task_id source_sha256 attempt provider model_id status observed_at verification_sha256 verified artifact_sha256 dependency_artifacts no_turn_verified zero_spend_verified no_external_effects_verified receipt_sha256")
    sealed(r,"receipt_sha256")
    status=r["status"];req(status in ("assigned","running","completed","failed","unknown"))
    req(type(r["dependency_artifacts"]) is dict and len(r["dependency_artifacts"])<=64)
    for k,v in r["dependency_artifacts"].items():token(k);dig(v)
    for key in ("verified","no_turn_verified","zero_spend_verified","no_external_effects_verified"):flag(r[key])
    for key in ("source_sha256","verification_sha256"):dig(r[key])
    if status=="completed":dig(r["artifact_sha256"])
    else:req(r["artifact_sha256"] is None)
    return r
def run(node_id,d):
    req(node_id==NODE);d=normalize_numbers(d);exact(d,"as_of catalog availability capacity tasks receipts")
    now=integer(d["as_of"]);models,groups=normalized_catalog(d["catalog"],now)
    avail={}
    for a in arr(d["availability"],512):
        exact(a,"provider model_id capabilities max_parallel observed_at verified evidence_sha256")
        key=(provider(a["provider"]),token(a["model_id"]));req(key not in avail and key in models)
        at=integer(a["observed_at"]);caps=unique(a["capabilities"],64)
        available=flag(a["verified"]) and 0<=now-at<=300000
        dig(a["evidence_sha256"]);avail[key]={"caps":caps,"slots":integer(a["max_parallel"],0,64) if available else 0}
    caps={}
    for c in arr(d["capacity"],256):
        exact(c,"provider group_id concurrency_limit quota_evidence_sha256")
        key=(provider(c["provider"]),token(c["group_id"]));req(key not in caps and key in groups)
        ev=dig(c["quota_evidence_sha256"])
        limit=integer(c["concurrency_limit"],0,64)
        caps[key]=limit if groups[key]["valid"] and ev==groups[key]["evidence_sha256"] else 0
    tasks={}
    for task in arr(d["tasks"],128):
        exact(task,"id source_sha256 deps capabilities allowed_providers max_attempts")
        k=token(task["id"]);req(k not in tasks)
        tasks[k]={"id":k,"source_sha256":dig(task["source_sha256"]),"deps":unique(task["deps"],64),
                  "capabilities":unique(task["capabilities"],64),"allowed_providers":unique(task["allowed_providers"],4,provider),
                  "max_attempts":integer(task["max_attempts"],1,4)}
        req(tasks[k]["allowed_providers"])
    req(tasks)
    order=[];remaining=set(tasks)
    while remaining:
        ready=sorted(k for k in remaining if set(tasks[k]["deps"]).issubset(order))
        if not ready:break
        order.extend(ready);remaining.difference_update(ready)
    graph=sha([tasks[k] for k in sorted(tasks)])
    def result(items,batch,reason=None):
        out={"node":NODE,"as_of":now,"graph_sha256":graph,"catalog_sha256":d["catalog"]["result_sha256"],
             "status":"HOLD" if reason else "READY_BATCH" if batch else "NO_READY_BATCH",
             "reason":reason,"tasks":[items[k] for k in sorted(items)],"ready_batch":batch,
             "advisory_only":True,"dispatch_authorized":False,"external_actions":0,"extra_llm_calls":0,
             "evidence_scope":"supplied evidence only; caller must atomically reserve/revalidate before actual execution"}
        out["result_sha256"]=sha(out);return out
    if remaining:
        return result({k:{"id":k,"state":"HOLD","reason":"invalid_or_cyclic_dependency"} for k in tasks},[],"invalid_or_cyclic_dependency")
    ledger={}
    for raw in arr(d["receipts"],128):
        r=receipt_body(raw);k=token(r["task_id"]);req(k in tasks and k not in ledger)
        req(r["source_sha256"]==tasks[k]["source_sha256"])
        attempt=integer(r["attempt"],1,tasks[k]["max_attempts"]);at=integer(r["observed_at"]);req(at<=now)
        p=provider(r["provider"]);mid=token(r["model_id"]);req(p in tasks[k]["allowed_providers"])
        if (p,mid) not in models:
            return result({n:{"id":n,"state":"HOLD","reason":"receipt_model_missing_from_catalog"} for n in tasks},[],"receipt_model_missing_from_catalog")
        ledger[k]=r
    # Existing assigned/running work consumes one concurrency unit from each shared
    # bucket, even if the model is no longer eligible. Unknown completion never retries.
    active_model={};active_group={}
    for r in ledger.values():
        if r["status"] not in ("assigned","running","unknown"):continue
        key=(r["provider"],r["model_id"]);active_model[key]=active_model.get(key,0)+1
        for g in models[key]["groups"]:active_group[g]=active_group.get(g,0)+1
    # A stale/unknown route's missing group is not permission to oversubscribe.
    unknown_active=any(r["status"] in ("assigned","running","unknown") and not models[(r["provider"],r["model_id"])]["groups"] for r in ledger.values())
    states={};batch=[]
    for k in order:
        task=tasks[k];r=ledger.get(k);depstates=[states[v] for v in task["deps"]]
        blockers=[v["id"] for v in depstates if v["state"] in ("BLOCKED","FAILED")]
        dep_artifacts={v["id"]:v["artifact_sha256"] for v in depstates if v["state"]=="COMPLETED"}
        dep_ready=len(dep_artifacts)==len(depstates)
        row={"id":k,"state":"HOLD","reason":"unknown","artifact_sha256":None}
        if r is not None and not r["verified"]:
            row.update(state="HOLD",reason="unverified_receipt")
        elif r is not None and (not dep_ready or r["dependency_artifacts"]!=dep_artifacts):
            row.update(state="BLOCKED",reason="receipt_dependency_mismatch")
        elif r and r["status"]=="completed":
            row.update(state="COMPLETED",reason="verified_supplied_artifact",artifact_sha256=r["artifact_sha256"])
        elif r and r["status"] in ("assigned","running","unknown"):
            row.update(state="RUNNING" if r["status"]=="running" and now-r["observed_at"]<=120000 else "HOLD",
                       reason="already_dispatched_or_completion_unknown")
        elif blockers:
            row.update(state="BLOCKED",reason="dependency_failed")
        elif not dep_ready:
            row.update(state="WAIT_DEPENDENCY",reason="dependency_artifact_missing")
        else:
            attempt=1;exclude=None
            if r and r["status"]=="failed":
                if not (r["no_turn_verified"] and r["zero_spend_verified"] and r["no_external_effects_verified"]
                        and now-r["observed_at"]<=300000 and r["attempt"]<task["max_attempts"]):
                    row.update(state="FAILED",reason="unsafe_or_exhausted_handover")
                    states[k]=row;continue
                attempt=r["attempt"]+1;exclude=r["provider"]
            candidates=[]
            if not unknown_active:
                for key,m in sorted(models.items()):
                    p,mid=key;a=avail.get(key)
                    if p not in task["allowed_providers"] or p==exclude or not m["eligible"] or a is None or not set(task["capabilities"]).issubset(a["caps"]):continue
                    if active_model.get(key,0)>=a["slots"]:continue
                    if not m["groups"] or any(active_group.get(g,0)>=caps.get(g,0) for g in m["groups"]):continue
                    # Prefer remaining explicit model slots, then deterministic provider/model key.
                    candidates.append((-(a["slots"]-active_model.get(key,0)),key))
            if candidates:
                _,key=min(candidates);p,mid=key
                active_model[key]=active_model.get(key,0)+1
                for g in models[key]["groups"]:active_group[g]=active_group.get(g,0)+1
                reservation={"task_id":k,"source_sha256":task["source_sha256"],"attempt":attempt,
                             "provider":p,"model_id":mid,"route_id":models[key]["route"],
                             "dependency_artifacts":dep_artifacts,"graph_sha256":graph}
                reservation["dispatch_key"]=sha(reservation)
                batch.append(reservation);row.update(state="READY",reason="safe_handover" if exclude else "eligible_review_only")
            else:row.update(state="HOLD",reason="no_verified_model_or_shared_capacity")
        states[k]=row
    return result(states,batch)
def describe(node_id):req(node_id==NODE);return {"id":NODE,"description":IDS[NODE],"advisory_only":True}
