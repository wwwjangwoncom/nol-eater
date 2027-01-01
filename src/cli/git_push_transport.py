"""One-role advisory Git transport preflight. Never executes or authenticates."""
import hashlib
import json
import re

NODE="git.push_transport_preflight.v1"
IDS={NODE:"Review an explicitly approved, bounded Git HTTPS transport retry"}
DEFAULT_BUFFER=1048576
MAX_BUFFER=5242880
BOOL_FIELDS={"owner_approved_one_retry","https_tls_verified","auth_verified","repo_push_permission","workflow_scope_required","workflow_scope_present","read_get_ok","force_requested"}
FIELDS=BOOL_FIELDS|{"host","last_push_http_status","failure_stage","pack_estimated_bytes","default_post_buffer_bytes","transport_retries_used","target_ref_state","target_ref","candidate_commit_sha"}

def digest(x):
    return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf8")).hexdigest()

def require(ok):
    if not ok: raise ValueError("Invalid bounded transport preflight input")

def run(node_id,d):
    require(node_id==NODE and type(d) is dict and set(d)==FIELDS)
    require(all(type(d[k]) is bool for k in BOOL_FIELDS))
    require(d["host"]=="github.com")
    require(type(d["target_ref"]) is str and re.fullmatch(r"refs/heads/feat/[A-Za-z0-9][A-Za-z0-9_./-]{0,99}",d["target_ref"]) and not any(x in ("",".","..") or x.endswith(".lock") or ".." in x or x.endswith(".") for x in d["target_ref"].split("/")))
    require(type(d["candidate_commit_sha"]) is str and re.fullmatch(r"[0-9a-f]{40}",d["candidate_commit_sha"]))
    d=dict(d)
    for k,b in (("last_push_http_status",599),("pack_estimated_bytes",2**53-1),("default_post_buffer_bytes",2**53-1),("transport_retries_used",100)):
        require(type(d[k]) in (int,float) and 0<=d[k]<=b and int(d[k])==d[k])
        d[k]=int(d[k])
    require(d["failure_stage"] in ("send-pack-post","other","unknown") and d["target_ref_state"] in ("absent","verified_fast_forward","conflict","unknown"))
    reasons=[]
    if not d["owner_approved_one_retry"]: reasons.append("owner_retry_approval_missing")
    if not d["https_tls_verified"] or not d["auth_verified"] or not d["repo_push_permission"]: reasons.append("auth_or_tls_unverified")
    if d["workflow_scope_required"] and not d["workflow_scope_present"]: reasons.append("workflow_scope_missing")
    if not d["read_get_ok"] or d["last_push_http_status"]!=401 or d["failure_stage"]!="send-pack-post": reasons.append("transport_failure_not_matched")
    if d["default_post_buffer_bytes"]!=DEFAULT_BUFFER or not DEFAULT_BUFFER<d["pack_estimated_bytes"]<=MAX_BUFFER: reasons.append("pack_buffer_evidence_outside_scope")
    if d["transport_retries_used"]!=0: reasons.append("retry_already_used")
    if d["force_requested"] or d["target_ref_state"] not in ("absent","verified_fast_forward"): reasons.append("unsafe_target_or_force")
    flags=[] if reasons else ["-c","http.version=HTTP/1.1","-c","http.postBuffer=5242880"]
    out={"node":NODE,"status":"HOLD" if reasons else "PLAN_ONLY","reasons":reasons,"command_scoped_flags":flags,"candidate_commit_sha":d["candidate_commit_sha"],"target_ref":d["target_ref"],"input_sha256":digest(d),"advisory_only":True,"external_actions":0,"runtime_llm_calls":0,"extra_llm_calls":0,"retry_limit":1,"success_not_guaranteed":True,"actual_push_authorization_required":True,"auth_settings_change":False}
    out["result_sha256"]=digest(out)
    return out

def describe(node_id):
    require(node_id==NODE)
    return {"id":NODE,"description":IDS[NODE],"version":"1.0.0","ports":{"input":"object","output":"object"},"contracts":{"input":"bounded, caller-verified sanitized transport evidence","output":"advisory fixed flags only; HOLD on all unmatched or unapproved evidence"},"capabilities":{"file":False,"network":False,"process":False,"llm":False},"advisory_only":True}
