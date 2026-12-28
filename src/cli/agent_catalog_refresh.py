"""Pure dynamic catalog comparison, not a transport or model invocation."""
import hashlib,json,re
NODE="agent.catalog_refresh_diff.v1"
IDS={NODE:"Compare supplied official CLI catalog snapshots, versions and shared quota groups"}
PROVIDERS=("antigravity","codex","claude","gemini")
SOURCES={"antigravity":"agy_models","codex":"codex_app_server","claude":"claude_official_metadata","gemini":"gemini_official_metadata"}
MAX=2**53-1
def req(x):
    if not x:raise ValueError("Invalid bounded catalog snapshot")
def exact(x,keys):req(type(x) is dict and set(x)==set(keys.split()))
def arr(x,n):req(type(x) is list and len(x)<=n);return x
def flag(x):req(type(x) is bool);return x
def tri(x):req(x is None or type(x) is bool);return x
def integer(x,l=0,h=MAX):req(type(x) in (int,float) and l<=x<=h and int(x)==x);return int(x)
def mat(x,p):req(type(x) is str and re.fullmatch(p,x) is not None);return x
def token(x):return mat(x,r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}")
def dig(x):return mat(x,r"[a-f0-9]{64}")
def enum(x,a):req(type(x) is str and x in a);return x
def sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def opt(x,f):return None if x is None else f(x)
def snap(x,now):
    exact(x,"provider source observed_at binary_version binary_sha256 source_sha256 catalog_complete source_verified authenticated overage_disabled models quotas")
    p=enum(x["provider"],PROVIDERS);req(x["source"]==SOURCES[p]);ts=integer(x["observed_at"]);req(ts<=now)
    complete=flag(x["catalog_complete"]);verified=flag(x["source_verified"]);auth=tri(x["authenticated"]);overage=tri(x["overage_disabled"])
    version=opt(x["binary_version"],token);binary=opt(x["binary_sha256"],dig);src=opt(x["source_sha256"],dig)
    req(not complete or (verified and version is not None and binary is not None and src is not None))
    qs={};models={}
    for q in arr(x["quotas"],64):
        exact(q,"group_id observed_at remaining_bp evidence_sha256 verified")
        k=token(q["group_id"]);req(k not in qs);at=integer(q["observed_at"]);req(at<=now)
        qv=flag(q["verified"]);bp=opt(q["remaining_bp"],lambda v:integer(v,0,10000));h=opt(q["evidence_sha256"],dig);req(not qv or h is not None)
        qs[k]={"group_id":k,"observed_at":at,"remaining_bp":bp if qv and now-at<=300000 else None,"evidence_sha256":h,"verified":qv,"fresh":now-at<=300000}
    for m in arr(x["models"],256):
        exact(m,"id route_id efforts default_effort listed route_verified quota_group_ids")
        mid=token(m["id"]);req(mid not in models);route=token(m["route_id"])
        efforts=[token(v) for v in arr(m["efforts"],32)];req(len(set(efforts))==len(efforts));default=opt(m["default_effort"],token);req(default is None or default in efforts)
        groups=[token(v) for v in arr(m["quota_group_ids"],32)];req(len(set(groups))==len(groups))
        listed=flag(m["listed"]);rverify=flag(m["route_verified"]);reasons=[]
        if not complete or not verified or now-ts>600000:reasons.append("catalog_incomplete_unverified_or_stale")
        if not listed or not rverify:reasons.append("route_unverified")
        if auth is not True:reasons.append("authentication_unverified")
        if overage is not True:reasons.append("overage_not_verified_disabled")
        if not groups or any(g not in qs or qs[g]["remaining_bp"] is None for g in groups):reasons.append("quota_unknown_or_stale")
        elif any(qs[g]["remaining_bp"]==0 for g in groups):reasons.append("quota_exhausted")
        models[mid]={"id":mid,"route_id":route,"efforts":sorted(efforts),"default_effort":default,"listed":listed,"route_verified":rverify,"quota_group_ids":sorted(groups),"status":"HOLD" if reasons else "ELIGIBLE_REVIEW_ONLY","reasons":reasons}
    req(not complete or bool(models))
    return {"provider":p,"source":x["source"],"observed_at":ts,"binary_version":version,"binary_sha256":binary,"source_sha256":src,"catalog_complete":complete,"source_verified":verified,"authenticated":auth,"overage_disabled":overage,"models":[models[k] for k in sorted(models)],"quotas":[qs[k] for k in sorted(qs)]}
def run(node_id,d):
    req(node_id==NODE);exact(d,"as_of prior current");now=integer(d["as_of"])
    def collection(v):
        out={}
        for s in arr(v,4):
            r=snap(s,now);req(r["provider"] not in out);out[r["provider"]]=r
        return out
    old=collection(d["prior"]);new=collection(d["current"]);rows=[]
    for p in sorted(set(old)|set(new)):
        a=old.get(p);b=new.get(p);am={m["id"]:m for m in a["models"] if m["listed"]} if a else {};bm={m["id"]:m for m in b["models"] if m["listed"]} if b else {}
        comparable=bool(a and b and a["catalog_complete"] and b["catalog_complete"] and a["source_verified"] and b["source_verified"] and a["observed_at"]<=b["observed_at"])
        changed=[]
        if comparable:
            for k in sorted(set(am)&set(bm)):
                changed_fields=[f for f in ("route_id","efforts","default_effort","quota_group_ids") if am[k][f]!=bm[k][f]]
                if changed_fields:changed.append({"id":k,"fields":changed_fields})
        rows.append({"provider":p,"comparison_status":"COMPARABLE" if comparable else "HOLD","added_ids":sorted(set(bm)-set(am)) if comparable else [],"removed_ids":sorted(set(am)-set(bm)) if comparable else [],"changed_models":changed,"binary_changed":None if not a or not b or a["binary_sha256"] is None or b["binary_sha256"] is None else a["binary_sha256"]!=b["binary_sha256"],"version_changed":None if not a or not b or a["binary_version"] is None or b["binary_version"] is None else a["binary_version"]!=b["binary_version"],"current_catalog":b,"current_catalog_sha256":None if b is None else sha(b)})
    out={"node":NODE,"as_of":now,"providers":rows,"advisory_only":True,"external_actions":0,"extra_llm_calls":0,"evidence_scope":"supplied snapshot attestations; list presence does not prove route access; no automatic installation or execution","quota_accounting":"one shared provider group gate; no multiplying model quotas"}
    out["result_sha256"]=sha(out);return out
def describe(node_id):req(node_id==NODE);return {"id":NODE,"description":IDS[NODE],"advisory_only":True}