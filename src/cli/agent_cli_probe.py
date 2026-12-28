"""Pure sanitizer/evidence gate for fixed-cli probe records; no subprocess here."""
import hashlib
import json
import math
import re

NODE="agent.cli_probe.v1"
IDS={NODE:"Validate and seal sanitized official CLI telemetry for route selection"}
PROVIDERS=("codex","claude","antigravity","gemini")
SOURCES={"codex":"codex_login_status","claude":"claude_auth_status",
         "antigravity":"agy_login_status","gemini":"gemini_version_only"}
QUOTA_SOURCES={"codex":"codex_app_server_rate_limits","antigravity":"agy_usage_json",
               "gemini":"gemini_stats_model","claude":"claude_usage"}
FIELDS={"id","checked_at","installed","version","authenticated","source","quota_source",
        "quota_buckets","official","authorized","zero_cost","capabilities","permissions","tools"}
def require(ok):
    if not ok: raise ValueError("Invalid sanitized probe record")
def tri(x):
    return x is None or type(x) is bool
def num(x,lo,hi):
    return type(x) in (int,float) and math.isfinite(x) and lo<=x<=hi
def hash_(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=True).encode()).hexdigest()
def labels(x):
    require(isinstance(x,list) and len(x)<=64 and all(isinstance(v,str) and re.fullmatch(r"[a-z][a-z0-9_.-]{0,119}",v) for v in x) and len(set(x))==len(x))
    return sorted(x)
def normalize(x):
    require(isinstance(x,dict) and set(x)==FIELDS and x["id"] in PROVIDERS)
    ident=x["id"]
    require(num(x["checked_at"],0,2**53-1) and int(x["checked_at"])==x["checked_at"])
    for key in ("installed","authenticated","official","authorized","zero_cost"):
        require(tri(x[key]))
    require(x["version"] is None or isinstance(x["version"],str) and re.fullmatch(r"[0-9]{1,5}\.[0-9]{1,5}\.[0-9]{1,5}(?:-[a-z0-9.-]{1,30})?",x["version"]))
    require(x["source"]==SOURCES[ident])
    require(x["quota_source"] is None or x["quota_source"]==QUOTA_SOURCES[ident])
    require(isinstance(x["quota_buckets"],list) and len(x["quota_buckets"])<=32)
    buckets=[]
    for b in x["quota_buckets"]:
        require(isinstance(b,dict) and set(b)=={"bucket","remaining_percent","window_minutes","resets_at"})
        require(isinstance(b["bucket"],str) and re.fullmatch(r"[a-z][a-z0-9_.-]{0,59}",b["bucket"]))
        require(num(b["remaining_percent"],0,100))
        for k in ("window_minutes","resets_at"):
            require(b[k] is None or num(b[k],0,2**53-1) and int(b[k])==b[k])
        buckets.append({"bucket":b["bucket"],"remaining_percent":b["remaining_percent"],
                        "window_minutes":None if b["window_minutes"] is None else int(b["window_minutes"]),
                        "resets_at":None if b["resets_at"] is None else int(b["resets_at"])})
    require(len({b["bucket"] for b in buckets})==len(buckets))
    require(not buckets or x["quota_source"] is not None)
    require(x["installed"] is True or x["authenticated"] is not True and not buckets and x["version"] is None)
    return {**x,"checked_at":int(x["checked_at"]),"quota_buckets":sorted(buckets,key=lambda b:b["bucket"]),
            **{k:labels(x[k]) for k in ("capabilities","permissions","tools")}}
def run(node_id,data):
    require(node_id==NODE and isinstance(data,dict) and set(data)=={"records","thresholds"})
    require(isinstance(data["records"],list) and len(data["records"])<=4 and isinstance(data["thresholds"],dict))
    require(set(data["thresholds"])<=set(PROVIDERS))
    normalized=[normalize(x) for x in data["records"]]
    require(len({x["id"] for x in normalized})==len(normalized))
    results=[]
    for x in sorted(normalized,key=lambda r:r["id"]):
        threshold=data["thresholds"].get(x["id"])
        required=None
        if threshold is not None:
            require(isinstance(threshold,dict) and set(threshold)=={"buckets","min_remaining_percent"})
            require(num(threshold["min_remaining_percent"],0,100) and threshold["min_remaining_percent"]>0)
            required=labels(threshold["buckets"]);require(bool(required))
        bucket={b["bucket"]:b for b in x["quota_buckets"]}
        quota=None
        if required and all(k in bucket for k in required):
            if all(bucket[k]["resets_at"] is not None and bucket[k]["resets_at"]>x["checked_at"] for k in required):
                quota=all(bucket[k]["remaining_percent"]>=threshold["min_remaining_percent"] for k in required)
        tested=x["installed"] is True and x["version"] is not None
        r={k:x[k] for k in ("id","official","installed","authenticated","authorized","zero_cost","capabilities","permissions","tools")}
        r.update(tested=tested,quota_sufficient=quota,evidence={"checked_at":x["checked_at"],"verified":tested,"sha256":hash_(x)})
        results.append({"route_candidate":r,"telemetry":x})
    out={"providers":results,"advisory_only":True,"external_actions":0,"extra_llm_calls":0,
         "evidence_scope":"Caller-supplied sanitized telemetry; installation/auth alone does not prove cost, authorization or quota."}
    return {**out,"result_sha256":hash_(out)}
def describe(node_id):
    return {"id":node_id,"name":"CLI Probe","description":IDS[node_id],"version":"1.0.0",
            "universe":"NOL offline automation","ports":{"input":"object","output":"object"},
            "contracts":{"input":"sanitized bounded telemetry","output":"advisory route candidates and evidence hashes"},
            "capabilities":dict.fromkeys(("file","network","env","time","random","state"),False),
            "backend":"python-stdlib","extra_llm_calls":0}
