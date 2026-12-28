"""Read-only supplied-evidence model inventory and dispatch-status ledger."""
import hashlib,json,re
INVENTORY="agent.model_inventory.v1"
DISPATCH="agent.dispatch_status.v1"
FAILURE="agent.dispatch_failure_gate.v1"
IDS={FAILURE:"Classify supplied failures; only verified no-turn initialization may propose fallback",INVENTORY:"Normalize official model list and shared quota evidence",DISPATCH:"Report observed job progress without inventing active states"}
PROVIDERS=("antigravity","claude","codex","gemini")
LIST_SOURCES={"antigravity":"agy_models","claude":"claude_official_models","codex":"codex_official_models","gemini":"gemini_official_models"}
STATES=("assigned","preflight","running","completed","failed","HOLD","indeterminate")
KINDS={"assigned":"assignment","preflight":"official_preflight","running":"process_heartbeat","completed":"process_result","failed":"process_result","HOLD":"gate_decision","indeterminate":"observation_error"}
TRANS={None:("assigned","HOLD","indeterminate"),"assigned":("preflight","HOLD","indeterminate"),"preflight":("running","completed","failed","HOLD","indeterminate"),"running":("running","completed","failed","HOLD","indeterminate"),"HOLD":("preflight","indeterminate"),"indeterminate":("preflight","running","completed","failed","HOLD"),"completed":(),"failed":()}
MAX=2**53-1
def req(x):
    if not x:raise ValueError("Invalid bounded dispatch evidence")
def exact(x,k):req(type(x) is dict and set(x)==set(k.split()))
def arr(x,n):req(type(x) is list and len(x)<=n);return x
def num(x,l=0,h=MAX):req(type(x) in (int,float) and l<=x<=h and int(x)==x);return int(x)
def flag(x):req(type(x) is bool);return x
def tri(x):req(x is None or type(x) is bool);return x
def mat(x,p):req(type(x) is str and re.fullmatch(p,x) is not None);return x
def token(x):return mat(x,r"[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,95}")
def digest(x):return mat(x,r"[0-9a-f]{64}")
def enum(x,a):req(type(x) is str and x in a);return x
def sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def seal(x):x.update(advisory_only=True,external_actions=0,extra_llm_calls=0);x["result_sha256"]=sha(x);return x
def fresh(now,then,ttl):return 0<=now-then<=ttl
def inventory(d):
    exact(d,"as_of providers");now=num(d["as_of"]);providers=[];seen=set()
    for p in arr(d["providers"],4):
        exact(p,"provider source observed_at source_sha256 official verified authenticated overage_disabled models quotas")
        pid=enum(p["provider"],PROVIDERS);req(pid not in seen);seen.add(pid)
        req(p["source"]==LIST_SOURCES[pid]);ts=num(p["observed_at"]);h=digest(p["source_sha256"])
        official=flag(p["official"]);verified=flag(p["verified"]);auth=tri(p["authenticated"]);overage=tri(p["overage_disabled"])
        qs={};models=[];mseen=set()
        for q in arr(p["quotas"],32):
            exact(q,"group_id remaining_bp observed_at evidence_sha256 verified")
            qid=token(q["group_id"]);req(qid not in qs);at=num(q["observed_at"]);qh=digest(q["evidence_sha256"]);qv=flag(q["verified"])
            bp=None if q["remaining_bp"] is None else num(q["remaining_bp"],0,10000)
            qs[qid]={"group_id":qid,"remaining_bp":bp if qv and fresh(now,at,300000) else None,"observed_at":at,"evidence_sha256":qh,"verified":qv,"fresh":fresh(now,at,300000)}
        for m in arr(p["models"],128):
            exact(m,"model_id listed available route_verified quota_group_ids")
            mid=token(m["model_id"]);req(mid not in mseen);mseen.add(mid)
            listed=flag(m["listed"]);available=tri(m["available"]);rverified=flag(m["route_verified"])
            groups=[token(g) for g in arr(m["quota_group_ids"],16)];req(len(set(groups))==len(groups))
            reason=[]
            if not official or not verified or not fresh(now,ts,600000):reason.append("listing_unverified_or_stale")
            if not listed:reason.append("not_listed")
            if available is not True or not rverified:reason.append("model_route_unverified")
            if auth is not True:reason.append("authentication_unverified")
            if overage is not True:reason.append("overage_not_verified_disabled")
            if not groups or any(g not in qs or qs[g]["remaining_bp"] is None for g in groups):reason.append("quota_unknown_or_stale")
            elif any(qs[g]["remaining_bp"]==0 for g in groups):reason.append("quota_exhausted")
            models.append({"model_id":mid,"listed":listed,"availability":available,"status":"HOLD" if reason else "ELIGIBLE_REVIEW_ONLY","reasons":reason,"quota_group_ids":sorted(groups)})
        providers.append({"provider":pid,"source":p["source"],"source_sha256":h,"observed_at":ts,"official":official,"verified":verified,"authenticated":auth,"overage_disabled":overage,"models":sorted(models,key=lambda m:m["model_id"]),"quotas":[qs[q] for q in sorted(qs)]})
    return seal({"node":INVENTORY,"as_of":now,"providers":sorted(providers,key=lambda p:p["provider"]),"quota_accounting":"shared group balances are never added or multiplied by model count","evidence_scope":"caller supplied official-source attestations; not independently fetched"})
def dispatch(d):
    exact(d,"as_of inventory_input jobs");now=num(d["as_of"])
    inv=inventory(d["inventory_input"]);req(inv["as_of"]==now)
    eligible={(p["provider"],m["model_id"]):m["status"] for p in inv["providers"] for m in p["models"]}
    jobs=[];seen=set()
    for j in arr(d["jobs"],128):
        exact(j,"job_id provider model_id scope source_sha256 receipts")
        jid=token(j["job_id"]);req(jid not in seen);seen.add(jid)
        pid=enum(j["provider"],PROVIDERS);mid=token(j["model_id"]);scope=token(j["scope"]);source=digest(j["source_sha256"])
        state=None;at=None;proof=None;usage=None;last_time=-1;reason="no_verified_receipt";malformed=False
        for r in arr(j["receipts"],256):
            exact(r,"job_id provider model_id scope source_sha256 observed_at state evidence_kind evidence_sha256 verified receipt_sha256 usage")
            t=num(r["observed_at"]);st=enum(r["state"],STATES);kind=enum(r["evidence_kind"],tuple(KINDS.values()));eh=digest(r["evidence_sha256"]);rh=digest(r["receipt_sha256"]);ver=flag(r["verified"])
            candidate={"job_id":token(r["job_id"]),"provider":enum(r["provider"],PROVIDERS),"model_id":token(r["model_id"]),"scope":token(r["scope"]),"source_sha256":digest(r["source_sha256"]),"observed_at":t,"state":st,"evidence_kind":kind,"evidence_sha256":eh,"verified":ver}
            u=r["usage"]
            if u is not None:
                exact(u,"input_tokens output_tokens verified evidence_sha256")
                u={"input_tokens":None if u["input_tokens"] is None else num(u["input_tokens"]),"output_tokens":None if u["output_tokens"] is None else num(u["output_tokens"]),"verified":flag(u["verified"]),"evidence_sha256":digest(u["evidence_sha256"])}
            candidate["usage"]=u
            if (rh!=sha(candidate) or not ver or t>now or t<=last_time or kind!=KINDS[st] or any(candidate[k]!=j[k] for k in ("job_id","provider","model_id","scope","source_sha256")) or st not in TRANS[state]):
                malformed=True;reason="receipt_mismatch_invalid_transition_or_unverified";break
            state=st;at=t;last_time=t;proof=eh;usage=(u if u is not None and u["verified"] else None);reason="verified_supplied_receipt"
        if malformed or state is None:state="indeterminate";at=None;proof=None;usage=None
        elif state=="running" and not fresh(now,at,120000):state="indeterminate";reason="stale_process_heartbeat";usage=None
        jobs.append({"job_id":jid,"provider":pid,"model_id":mid,"scope":scope,"source_sha256":source,"state":state,"observed_at":at,"evidence_sha256":proof,"usage":usage,"reason":reason,"current_model_eligibility":eligible.get((pid,mid),"HOLD")})
    return seal({"node":DISPATCH,"as_of":now,"inventory_sha256":inv["result_sha256"],"jobs":sorted(jobs,key=lambda j:j["job_id"]),"evidence_scope":"caller supplied receipts only; no process monitoring or execution"})
def failure(d):
    exact(d,"as_of inventory_input job_id source_sha256 provider model_id failure_receipt fallback_provider fallback_model_id fallback_approved prior_fallbacks")
    now=num(d["as_of"]);inv=inventory(d["inventory_input"]);req(inv["as_of"]==now)
    jid=token(d["job_id"]);source=digest(d["source_sha256"]);pid=enum(d["provider"],PROVIDERS);mid=token(d["model_id"])
    fb=enum(d["fallback_provider"],PROVIDERS);fm=token(d["fallback_model_id"]);approved=flag(d["fallback_approved"]);attempts=num(d["prior_fallbacks"],0,100)
    r=d["failure_receipt"]
    exact(r,"job_id source_sha256 provider model_id observed_at stage error_category turn_started completion_known external_effects_verified_none spend_verified_zero verified evidence_sha256 receipt_sha256")
    c={"job_id":token(r["job_id"]),"source_sha256":digest(r["source_sha256"]),"provider":enum(r["provider"],PROVIDERS),"model_id":token(r["model_id"]),"observed_at":num(r["observed_at"]),"stage":enum(r["stage"],("preflight","initialization","turn","unknown")),"error_category":enum(r["error_category"],("authentication","rate_limit","initialization","execution","unknown")),"turn_started":tri(r["turn_started"]),"completion_known":tri(r["completion_known"]),"external_effects_verified_none":flag(r["external_effects_verified_none"]),"spend_verified_zero":flag(r["spend_verified_zero"]),"verified":flag(r["verified"]),"evidence_sha256":digest(r["evidence_sha256"])}
    matched=digest(r["receipt_sha256"])==sha(c) and c["verified"] and fresh(now,c["observed_at"],300000) and all(c[k]==d[k] for k in ("job_id","source_sha256","provider","model_id"))
    classification="uncertain_completion"
    if matched:
        if c["stage"]=="preflight" and c["turn_started"] is False:classification={"authentication":"auth","rate_limit":"rate_limit"}.get(c["error_category"],"preflight")
        elif c["stage"]=="initialization" and c["error_category"]=="initialization" and c["turn_started"] is False and c["completion_known"] is True:classification="initialization_no_turn"
        elif c["stage"]=="turn" and c["turn_started"] is True and c["completion_known"] is True:classification="post_turn_failure"
    elig=next((m["status"] for p in inv["providers"] if p["provider"]==fb for m in p["models"] if m["model_id"]==fm),"HOLD")
    ready=classification=="initialization_no_turn" and c["external_effects_verified_none"] and c["spend_verified_zero"] and fb!=pid and approved and attempts==0 and elig=="ELIGIBLE_REVIEW_ONLY"
    return seal({"node":FAILURE,"job_id":jid,"source_sha256":source,"provider":pid,"model_id":mid,"classification":classification,"receipt_matched":matched,"fallback_status":"REVIEW_ONLY" if ready else "HOLD","fallback_candidate":{"provider":fb,"model_id":fm} if ready else None,"retry_authorized":False,"inventory_sha256":inv["result_sha256"],"evidence_scope":"caller supplied verified receipt only; no retry or model execution"})
def describe(node_id):req(node_id in IDS);return {"id":node_id,"description":IDS[node_id],"advisory_only":True}
def run(node_id,data):req(node_id in IDS);return inventory(data) if node_id==INVENTORY else failure(data) if node_id==FAILURE else dispatch(data)