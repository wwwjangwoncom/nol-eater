"""Pure repeat-nudge decision. No conversation observation or message sending."""
import hashlib,json,re
NODE="meta.repeat_detect_nudge.v1"
IDS={NODE:"Suggest reusable NOL node using bounded observed execution evidence"}
def require(x):
    if not x:raise ValueError("Invalid repeat-nudge input")
def fields(v,keys):require(type(v) is dict and set(v)==set(keys))
def digest(v):require(type(v) is str and re.fullmatch(r"[a-f0-9]{64}",v));return v
def identifier(v):require(type(v) is str and re.fullmatch(r"[a-z][a-z0-9_.-]{0,127}",v));return v
def flag(v):require(type(v) is bool);return v
def arr(v,n):require(type(v) is list and len(v)<=n);return v
def sha(v):return hashlib.sha256(json.dumps(v,sort_keys=True,separators=(",",":"),ensure_ascii=False).encode()).hexdigest()
def run(node_id,v):
    require(node_id==NODE);fields(v,("phase","workflow_signature","completed_runs","manual_steps","existing_node","decision","always_offer"))
    require(v["phase"] in ("before_reply","work_completion"));sig=digest(v["workflow_signature"]);always=flag(v["always_offer"])
    done=set();all_runs=set()
    for row in arr(v["completed_runs"],1000):
        fields(row,("workflow_signature","execution_sha256"));w=digest(row["workflow_signature"]);e=digest(row["execution_sha256"]);require((w,e) not in all_runs);all_runs.add((w,e))
        if w==sig:done.add(e)
    groups={};seen=set()
    for row in arr(v["manual_steps"],1000):
        fields(row,("workflow_signature","step_signature","execution_sha256"));w=digest(row["workflow_signature"]);step=digest(row["step_signature"]);execution=digest(row["execution_sha256"]);k=(w,step,execution);require(k not in seen);seen.add(k)
        if w==sig:groups.setdefault(step,set()).add(execution)
    max_manual=max((len(x) for x in groups.values()),default=0)
    existing=v["existing_node"];reuse=None
    if existing is not None:
        fields(existing,("node_id","workflow_signature","source_sha256","verified"));identifier(existing["node_id"]);digest(existing["source_sha256"]);w=digest(existing["workflow_signature"]);verified=flag(existing["verified"])
        if w==sig and verified:reuse=existing["node_id"]
    decision=v["decision"];fields(decision,("workflow_signature","state"));d=digest(decision["workflow_signature"])
    state=decision["state"];require(state in ("none","approved","rejected","deferred","pending"))
    if d!=sig:state="none"
    picker=None
    if reuse is not None:route,reason="VERIFIED_REUSE","exact_verified_node_supplied"
    elif state=="approved":route,reason="APPROVED_BUILD_PENDING","approval_already_recorded"
    elif state in ("rejected","deferred","pending"):route,reason="NO_NUDGE","decision_already_recorded"
    elif len(done)>=3 or max_manual>=2 or always and (done or max_manual):
        route="OFFER";reason="repeated_completed_work" if len(done)>=3 else "repeated_manual_step" if max_manual>=2 else "always_offer_with_observation"
        picker={"question":"놀이터에 추가할까요?","options":[{"label":"놀이터에 추가","value":"add"},{"label":"이번에는 제외","value":"skip"}]}
    else:route,reason="NO_NUDGE","insufficient_observed_repetition"
    result={"phase":v["phase"],"workflow_signature":sig,"route":route,"reason":reason,"verified_node_id":reuse,"completed_run_count":len(done),"max_manual_step_repeat":max_manual,"always_offer":always,"current_decision":state,"picker":picker,"observation_scope":"caller_supplied_canonical_evidence_only","runtime_interception":False,"automatic_invocation":False,"external_actions":0,"extra_llm_calls":0}
    return {**result,"result_sha256":sha(result)}
def describe(node_id):
    require(node_id==NODE);return {"id":NODE,"name":IDS[NODE],"description":IDS[NODE],"version":"1.0.0","universe":"NOL offline automation","ports":{"input":"object","output":"object"},"contracts":{"input":"bounded canonical workflow evidence and current decision","output":"advisory repeat decision and optional picker payload"},"capabilities":dict.fromkeys(("file","network","env","time","random","state"),False),"backend":"python-stdlib","extra_llm_calls":0}
