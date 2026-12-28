"""Offline single-node replay receipt verifier. No source/plugin execution."""
import hashlib,json,re
NODE="debug.node_replay.v1"
IDS={NODE:"Verify single-node replay evidence, deterministic diffs, breakpoints and patch replay"}
def ck(x):
    if not x:raise ValueError("Invalid bounded replay evidence")
def exact(x,keys):ck(type(x) is dict and set(x)==set(keys))
def arr(x,n):ck(type(x) is list and len(x)<=n);return x
def rx(x,p):ck(type(x) is str and re.fullmatch(p,x) is not None);return x
def digest(x):return rx(x,r"[0-9a-f]{64}")
def identifier(x):return rx(x,r"[a-z][a-z0-9_.-]{1,120}\.v1")
def boolean(x):ck(type(x) is bool);return x
def integer(v,min=0,max=2**53-1):ck(type(v) in (int,float) and min<=v<=max and int(v)==v);return int(v)
def normal(v):
    count=0
    def visit(x,d):
        nonlocal count
        count+=1;ck(count<=10000 and d<=20)
        if x is None or type(x) is bool:return x
        if type(x) in (int,float):return integer(x,-(2**53-1))
        if type(x) is str:ck(len(x)<=4096 and not any(0xd800<=ord(c)<=0xdfff for c in x));return x
        if type(x) is list:return [visit(a,d+1) for a in x]
        ck(type(x) is dict and all(type(k) is str and len(k)<=256 and not any(0xd800<=ord(c)<=0xdfff for c in k) and k not in ("__proto__","constructor","prototype") for k in x))
        return {k:visit(x[k],d+1) for k in sorted(x)}
    return visit(v,0)
def canon(x):return json.dumps(normal(x),sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False)
def sha(x):return hashlib.sha256(canon(x).encode()).hexdigest()
def outcome(x):
    ck(type(x) is dict)
    if x.get("kind")=="error":exact(x,("kind","code"));return {"kind":"error","code":rx(x["code"],r"[A-Z][A-Z0-9_]{0,63}")}
    exact(x,("kind","value"));ck(x["kind"]=="value");return {"kind":"value","value":normal(x["value"])}
def env(x):
    exact(x,("runtime","version","platform","locale","network","extra_llm_calls"));ck(x["runtime"] in ("python","javascript","rust","cpp"))
    for k in ("version","platform","locale"):rx(x[k],r"[A-Za-z0-9 ._+:-]{1,128}")
    ck(x["network"]=="disabled_for_node" and integer(x["extra_llm_calls"])==0);return normal(x)
def receipt(x):
    exact(x,("node_id","source_sha256","input_sha256","env_sha256","outcome","outcome_sha256","exit_code","stdout_sha256","stderr_sha256","extra_llm_calls"))
    z={"node_id":identifier(x["node_id"]),"source_sha256":digest(x["source_sha256"]),"input_sha256":digest(x["input_sha256"]),"env_sha256":digest(x["env_sha256"]),"outcome":outcome(x["outcome"]),"outcome_sha256":digest(x["outcome_sha256"]),"exit_code":integer(x["exit_code"],0,255),"stdout_sha256":digest(x["stdout_sha256"]),"stderr_sha256":digest(x["stderr_sha256"]),"extra_llm_calls":integer(x["extra_llm_calls"])}
    return z
def diff(expected,observed):
    out=[];truncated=False
    def add(p,k,a,b):
        nonlocal truncated
        if len(out)>=100:truncated=True;return
        out.append({"pointer":p,"kind":k,"expected":a,"observed":b})
    def ptr(p,k):return p+"/"+str(k).replace("~","~0").replace("/","~1")
    def visit(a,b,p):
        if canon(a)==canon(b):return
        if type(a) is dict and type(b) is dict:
            for k in sorted(set(a)|set(b)):
                if k not in a:add(ptr(p,k),"unexpected",None,b[k])
                elif k not in b:add(ptr(p,k),"missing",a[k],None)
                else:visit(a[k],b[k],ptr(p,k))
        elif type(a) is list and type(b) is list:
            for i in range(max(len(a),len(b))):
                if i>=len(a):add(ptr(p,i),"unexpected",None,b[i])
                elif i>=len(b):add(ptr(p,i),"missing",a[i],None)
                else:visit(a[i],b[i],ptr(p,i))
        else:add(p,"different",a,b)
    visit(expected,observed,"")
    return out,truncated
def run(node_id,d):
    ck(node_id==NODE);exact(d,("snapshot","oracle","pre_replays","patch","breakpoint"))
    s=d["snapshot"];exact(s,("node_id","source_sha256","input","input_sha256","environment","env_sha256","recorded_outcome","recorded_outcome_sha256"))
    nid=identifier(s["node_id"]);ck(nid!=NODE);source=digest(s["source_sha256"]);inp=normal(s["input"]);ih=digest(s["input_sha256"]);e=env(s["environment"]);eh=digest(s["env_sha256"]);recorded=outcome(s["recorded_outcome"]);rh=digest(s["recorded_outcome_sha256"])
    o=d["oracle"];exact(o,("expected","expected_sha256","verified","evidence_sha256"));expected=outcome(o["expected"]);xh=digest(o["expected_sha256"]);verified=boolean(o["verified"]);proof=digest(o["evidence_sha256"])
    bp=d["breakpoint"];ck(bp is None or bp in ("binding","oracle","pre_replay_1","pre_replay_2","diff","patch_scope","post_replay_1","post_replay_2"))
    pre=[receipt(x) for x in arr(d["pre_replays"],2)];reasons=[];trace=[]
    def step(name,ok,reason=None,details=None):
        trace.append({"step":len(trace)+1,"phase":name,"status":"pass" if ok else "hold","breakpoint":name==bp,"reason":reason,"details":details})
        if not ok:reasons.append(reason)
        return ok
    bound=step("binding",ih==sha(inp) and eh==sha(e) and rh==sha(recorded),"snapshot_hash_mismatch" if ih!=sha(inp) or eh!=sha(e) or rh!=sha(recorded) else None,{"node_id":nid,"source_sha256":source,"input_sha256":ih,"env_sha256":eh})
    ov=step("oracle",verified and xh==sha(expected),"oracle_unverified_or_hash_mismatch" if not verified or xh!=sha(expected) else None,{"expected_sha256":xh,"evidence_sha256":proof})
    def check_replay(r,src,ex,name):
        bound_r=(r["node_id"]==nid and r["source_sha256"]==src and r["input_sha256"]==ih and r["env_sha256"]==eh and r["outcome_sha256"]==sha(r["outcome"]) and r["extra_llm_calls"]==0 and ((r["outcome"]["kind"]=="error" and r["exit_code"]!=0) or (r["outcome"]["kind"]=="value" and r["exit_code"]==0)))
        ok=bound_r and canon(r["outcome"])==canon(ex)
        return step(name,ok,None if ok else "replay_binding_or_outcome_mismatch",{"outcome_sha256":r["outcome_sha256"],"stdout_sha256":r["stdout_sha256"],"stderr_sha256":r["stderr_sha256"],"exit_code":r["exit_code"]})
    stable=True
    for i in range(2):
        if i>=len(pre):stable=step("pre_replay_"+str(i+1),False,"missing_pre_replay") and stable
        else:stable=check_replay(pre[i],source,recorded,"pre_replay_"+str(i+1)) and stable
    diffs,truncated=diff(expected,recorded)
    mismatch=step("diff",bool(diffs),"recorded_outcome_matches_oracle" if not diffs else None,{"difference_count":len(diffs),"truncated":truncated})
    reproduced=bound and ov and stable and mismatch
    patch=d["patch"];status="REPRODUCED" if reproduced else "HOLD";patched=None
    if patch is not None:
        exact(patch,("node_id","before_source_sha256","after_source_sha256","changed_node_ids","scope_verified","scope_evidence_sha256","post_replays"));pid=identifier(patch["node_id"]);before=digest(patch["before_source_sha256"]);after=digest(patch["after_source_sha256"]);ids=[identifier(x) for x in arr(patch["changed_node_ids"],16)];scope=boolean(patch["scope_verified"]);sp=digest(patch["scope_evidence_sha256"]);post=[receipt(x) for x in arr(patch["post_replays"],2)]
        ok_scope=step("patch_scope",reproduced and pid==nid and before==source and after!=source and ids==[nid] and scope,None if reproduced and pid==nid and before==source and after!=source and ids==[nid] and scope else "patch_scope_unverified_or_not_single_node",{"before_source_sha256":before,"after_source_sha256":after,"scope_evidence_sha256":sp})
        patched=ok_scope
        for i in range(2):
            if i>=len(post):patched=step("post_replay_"+str(i+1),False,"missing_post_replay") and patched
            else:patched=check_replay(post[i],after,expected,"post_replay_"+str(i+1)) and patched
        status="VERIFIED_PATCH" if patched else "HOLD"
    result={"status":status,"node_id":nid,"reproduced":reproduced,"patch_verified":patched,"expected_outcome_sha256":xh,"recorded_outcome_sha256":rh,"diff":diffs,"diff_truncated":truncated,"trace":trace,"breakpoint":bp,"breakpoint_reached":any(t["breakpoint"] for t in trace),"reasons":reasons,"scope":"caller supplied replay and single-node patch receipts; no source execution or universal causal proof","advisory_only":True,"external_actions":0,"extra_llm_calls":0}
    return {**result,"result_sha256":sha(result)}
def describe(id):
    ck(id==NODE);return {"id":NODE,"description":IDS[NODE],"version":"1.0.0","capabilities":dict.fromkeys(("file","network","env","time","random","state"),False),"backend":"python-stdlib","extra_llm_calls":0}