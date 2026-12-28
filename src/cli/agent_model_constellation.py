"""Pure sanitized catalog projection. No network, model calls, or writes."""
import re,json,hashlib
from agent_execution_dag import normalize_numbers
NODE="agent.model_constellation.v1"
IDS={NODE:"Provider-agnostic model stars, safe eligibility and receipt-only assignments"}
TOKEN=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
HEX=re.compile(r"[a-f0-9]{64}\Z")
def check(ok):
    if not ok: raise ValueError("Invalid constellation evidence")
def token(x):
    check(type(x) is str and TOKEN.fullmatch(x));return x
def digest(x):
    check(type(x) is str and HEX.fullmatch(x));return x
def sha(x):return hashlib.sha256(json.dumps(normalize_numbers(x),sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def sealed(x):
    check(type(x) is dict and digest(x.get("result_sha256"))==sha({k:v for k,v in x.items() if k!="result_sha256"}));return x
def exact(x,k):check(type(x) is dict and set(x)==set(k.split()))
def bounded(x,n):check(type(x) is list and len(x)<=n);return x
def integer(x):check(type(x) in (int,float) and 0<=x<=2**53-1 and int(x)==x);return int(x)
def tokens(xs,n):v=[token(x) for x in bounded(xs,n)];check(len(set(v))==len(v));return sorted(v)
def run(node,d):
    check(node==NODE);exact(d,"as_of catalog additional_catalogs dispatch")
    now=integer(d["as_of"]);c=sealed(d["catalog"]);check(c["node"]=="agent.catalog_refresh_diff.v1" and c["advisory_only"] is True and c["extra_llm_calls"]==0 and c["external_actions"]==0 and integer(c["as_of"])<=now)
    providers={}
    def insert(p,models,status):
        check(p not in providers);providers[p]={"id":p,"evidence_status":status,"model_count":len(models),"models":sorted(models,key=lambda m:m["id"])}
    for row in bounded(c["providers"],4):
        p=token(row["provider"]);cur=row["current_catalog"]
        if cur is None:insert(p,[],"NOT_DISCOVERED");continue
        check(digest(row["current_catalog_sha256"])==sha(cur) and cur["provider"]==p)
        fresh=0<=now-integer(cur["observed_at"])<=600000 and now-integer(c["as_of"])<=300000
        status="OFFICIAL_LIST" if cur["catalog_complete"] is True and cur["source_verified"] is True and fresh else "NOT_DISCOVERED"
        models=[];seen=set()
        for m in bounded(cur["models"],256):
            mid=token(m["id"]);check(mid not in seen);seen.add(mid)
            if m["listed"] is not True:continue
            rs=tokens(m["reasons"],32)
            if not fresh:rs=sorted(set(rs+["catalog_stale"]))
            eligible=m["status"]=="ELIGIBLE_REVIEW_ONLY" and not rs and fresh and status=="OFFICIAL_LIST"
            models.append(dict(id=mid,name=mid,provider=p,status="REVIEW_ONLY" if eligible else "HOLD",listed=True,capabilities=tokens(m["efforts"],32),quota_group_ids=tokens(m["quota_group_ids"],32),reasons=rs or ([] if eligible else ["listing_unverified"])))
        insert(p,models,status)
    # Generic vendor/local connectors: supplied sealed metadata only, no implicit trust or availability.
    # Unknown connector route must be independently validated before eligibility.
    for r in bounded(d["additional_catalogs"],32):
        exact(r,"provider source_id observed_at source_sha256 catalog_verified models")
        p=token(r["provider"]);token(r["source_id"]);digest(r["source_sha256"]);at=integer(r["observed_at"]);check(at<=now and type(r["catalog_verified"]) is bool)
        models=[];seen=set()
        for m in bounded(r["models"],256):
            exact(m,"id name capabilities");mid=token(m["id"]);name=token(m["name"]);check(mid not in seen);seen.add(mid)
            models.append(dict(id=mid,name=name,provider=p,status="HOLD",listed=True,capabilities=tokens(m["capabilities"],32),quota_group_ids=[],reasons=["connector_route_not_verified"]))
        insert(p,models,"SUPPLIED_LIST" if r["catalog_verified"] and now-at<=600000 else "UNVERIFIED_LIST")
    assignments=[];keys={(p,m["id"]) for p,v in providers.items() for m in v["models"]}
    if d["dispatch"] is not None:
        disp=sealed(d["dispatch"]);check(disp["node"]=="agent.dispatch_status.v1" and disp["advisory_only"] is True and disp["extra_llm_calls"]==0 and disp["external_actions"]==0 and integer(disp["as_of"])<=now)
        seen=set()
        for j in bounded(disp["jobs"],128):
            p=token(j["provider"]);mid=token(j["model_id"]);key=token(j["job_id"]);check(key not in seen);seen.add(key)
            # No raw job name/paths or scope exported. stable anonymized ID.
            if (p,mid) not in keys or j["reason"]!="verified_supplied_receipt" or j["evidence_sha256"] is None:continue
            if j["state"] not in ("assigned","preflight","running","completed","failed","HOLD"):continue
            at=integer(j["observed_at"]);check(at<=now)
            if j["state"]=="running" and now-at>120000:continue
            assignments.append(dict(provider=p,model_id=mid,job_id=sha(key)[:16],state=j["state"],evidence_sha256=digest(j["evidence_sha256"])))
    result={"node":NODE,"as_of":now,"providers":[providers[k] for k in sorted(providers)],"assignments":sorted(assignments,key=lambda x:(x["provider"],x["model_id"],x["job_id"])),"source_sha256":c["result_sha256"],"extra_llm_calls":0,"external_actions":0,"evidence_scope":"sealed supplied metadata, no live model call; listing does not establish available execution"}
    result["result_sha256"]=sha(result);return result
def describe(node):check(node==NODE);return {"id":NODE,"description":IDS[node],"advisory_only":True}
