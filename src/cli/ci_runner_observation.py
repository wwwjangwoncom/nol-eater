"""Pure advisory CI runner observation: immutable job refs, state receipts, test-step bindings.

Consumes caller-supplied, already-fetched CI observations only. It never touches
the network, clock or processes, never executes tests, never reserves a runner
and never claims a release PASS. `ready_for_review` means only that the supplied
evidence shows the exact named step and its job completed successfully.
"""
import hashlib,json,re
NODE="ci.runner_observation.v1"
IDS={NODE:"Deterministic CI job/step observation refs, state receipts and test_id step bindings"}
MAX=2**53-1
REPO=re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})/[A-Za-z0-9_.-]{1,100}\Z")
SHA1=re.compile(r"[0-9a-f]{40}\Z")
TOKEN=re.compile(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}\Z")
TEXT=re.compile(r"[^\x00-\x1f\x7f]{1,200}\Z")
OS=re.compile(r"(ubuntu|windows|macos)-[A-Za-z0-9][A-Za-z0-9._-]{0,62}\Z")
QUEUED={"queued","waiting","requested","pending"}
FAIL={"failure","timed_out","startup_failure"}
def req(v,msg="invalid CI runner observation"):
    if not v:raise ValueError(msg)
def exact(x,k):req(type(x) is dict and set(x)==set(k.split()))
def arr(x,n):req(type(x) is list and len(x)<=n);return x
def text(x):req(type(x) is str and TEXT.fullmatch(x) is not None and x==x.strip());return x
def token(x):req(type(x) is str and TOKEN.fullmatch(x) is not None);return x
def integer(x,lo=0,hi=MAX):
    req(type(x) in (int,float) and lo<=x<=hi and int(x)==x);return int(x)
def normalize_numbers(x):
    if type(x) in (int,float):return integer(x,-MAX,MAX)
    if type(x) is dict:return {k:normalize_numbers(v) for k,v in x.items()}
    if type(x) is list:return [normalize_numbers(v) for v in x]
    return x
def sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def head(x):req(type(x) is str and SHA1.fullmatch(x) is not None);return x
def word(x):req(type(x) is str and re.fullmatch(r"[a-z_]{1,32}",x) is not None);return x
def state(status,conclusion):
    """Distinct state; skipped/neutral/unknown/missing conclusions are never SUCCESS."""
    s=word(status);c=None if conclusion is None else word(conclusion)
    if s in QUEUED:return "QUEUED" if c is None else "UNKNOWN"
    if s=="in_progress":return "RUNNING" if c is None else "UNKNOWN"
    if s!="completed":return "UNKNOWN"
    return "SUCCESS" if c=="success" else "FAIL" if c in FAIL else "CANCELLED" if c=="cancelled" else "UNKNOWN"
def os_label(labels):
    found=sorted({l for l in labels if OS.fullmatch(l)})
    return found[0] if len(found)==1 else None
def run(node_id,data):
    req(node_id==NODE);d=data;exact(d,"repository as_of runs bindings")
    repo=d["repository"];req(type(repo) is str and REPO.fullmatch(repo) is not None and repo.split("/")[1] not in (".",".."))
    now=integer(d["as_of"]);runs={};jobs={};total_steps=0
    for r in arr(d["runs"],64):
        exact(r,"id attempt head_sha workflow status conclusion jobs")
        k=(integer(r["id"],1),integer(r["attempt"],1,1000));req(k not in runs)
        row={"id":k[0],"attempt":k[1],"head_sha":head(r["head_sha"]),"workflow":text(r["workflow"]),
             "run_state":state(r["status"],r["conclusion"]),"run_status":r["status"],"run_conclusion":r["conclusion"]}
        runs[k]=row;checks=set()
        for j in arr(r["jobs"],64):
            exact(j,"id run_id attempt head_sha name status conclusion labels steps")
            jid=integer(j["id"],1);req(jid not in jobs and len(jobs)<256)
            req(integer(j["run_id"],1)==k[0] and integer(j["attempt"],1,1000)==k[1] and head(j["head_sha"])==row["head_sha"])
            check=text(j["name"]);req(check not in checks);checks.add(check)
            labels=sorted(text(l) for l in arr(j["labels"],16));req(len(labels)==len(set(labels)))
            steps={};numbers=set();names=set()
            for s in arr(j["steps"],128):
                exact(s,"number name status conclusion")
                n=integer(s["number"],1,10000);nm=text(s["name"]);total_steps+=1;req(total_steps<=8192 and n not in numbers and nm not in names);numbers.add(n);names.add(nm)
                steps[nm]={"number":n,"name":nm,"state":state(s["status"],s["conclusion"]),"status":s["status"],"conclusion":s["conclusion"]}
            ident={"repository":repo,"head_sha":row["head_sha"],"run_id":k[0],"attempt":k[1],"job_id":jid,
                   "workflow":row["workflow"],"check":check,"os_label":os_label(labels)}
            jobs[jid]={"run":row,"ident":ident,"ref":"ci-job:"+sha(ident),"steps":steps,
                       "job_state":state(j["status"],j["conclusion"]),"job_status":j["status"],"job_conclusion":j["conclusion"],"labels":labels}
    refs=[];receipts=[]
    for jid in sorted(jobs):
        j=jobs[jid];refs.append({"ref":j["ref"],**j["ident"]})
        snap={"run_state":j["run"]["run_state"],"run_status":j["run"]["run_status"],"run_conclusion":j["run"]["run_conclusion"],
              "job_state":j["job_state"],"job_status":j["job_status"],"job_conclusion":j["job_conclusion"],"labels":j["labels"],
              "steps":[{k:v for k,v in j["steps"][n].items()} for n in sorted(j["steps"],key=lambda n:j["steps"][n]["number"])]}
        snap_sha=sha(snap)
        receipts.append({"ref":j["ref"],"as_of":now,"run_state":snap["run_state"],"job_state":snap["job_state"],
                         "snapshot_sha256":snap_sha,"evidence_sha256":sha({"repository":repo,"ref":j["ref"],"as_of":now,"snapshot_sha256":snap_sha}),
                         "snapshot":snap})
    bindings=set();out=[];edges=[];step_edges={}
    for b in arr(d["bindings"],256):
        exact(b,"test_id run_id attempt job_id head_sha workflow check os_label step_name")
        t=token(b["test_id"]);bind_key=(t,integer(b["job_id"],1),text(b["step_name"]));req(bind_key not in bindings);bindings.add(bind_key)
        j=jobs.get(integer(b["job_id"],1));req(j is not None)
        i=j["ident"]
        req(i["run_id"]==integer(b["run_id"],1) and i["attempt"]==integer(b["attempt"],1,1000) and i["head_sha"]==head(b["head_sha"])
            and i["workflow"]==text(b["workflow"]) and i["check"]==text(b["check"]))
        want=b["os_label"];req(type(want) is str and OS.fullmatch(want) is not None)
        req(i["os_label"] is None or i["os_label"]==want)
        step=j["steps"].get(text(b["step_name"]))
        step_ref=None;reason=None
        if i["os_label"] is None:reason="os_label_unknown_or_ambiguous"
        elif step is None:reason="no_steps_observed" if not j["steps"] else "step_not_found"
        elif step["state"]!="SUCCESS":reason="step_"+step["state"].lower()
        elif j["job_state"]!="SUCCESS":reason="job_"+j["job_state"].lower()
        if step is not None:
            step_ref="ci-step:"+sha({"job_ref":j["ref"],"step_number":step["number"],"step_name":step["name"]})
            step_edges[step_ref]={"type":"job_observed_step","from":j["ref"],"to":step_ref}
            edges.append({"type":"observed_step_for_test","from":step_ref,"to":"test:"+t,"status":"OBSERVED_STEP_SUCCESS" if reason is None else "HOLD"})
        out.append({"test_id":t,"job_id":i["job_id"],"os_label":i["os_label"],"head_sha":i["head_sha"],"workflow":i["workflow"],"check":i["check"],"job_ref":j["ref"],"step_ref":step_ref,"run_state":j["run"]["run_state"],"job_state":j["job_state"],
                    "expected_step_name":b["step_name"],"step_state":None if step is None else step["state"],
                    "status":"OBSERVED_STEP_SUCCESS" if reason is None else "HOLD","reason":reason,"ready_for_review":reason is None})
    out.sort(key=lambda x:(x["test_id"],x["job_ref"],x["step_ref"] or "",x["expected_step_name"]));edges.extend(step_edges.values());edges.sort(key=lambda e:(e["type"],e["to"],e["from"]))
    res={"node":NODE,"repository":repo,"as_of":now,"resource_refs":refs,"receipts":receipts,"bindings":out,"edges":edges,
         "ready_for_review":[{k:b[k] for k in ("test_id","job_id","os_label","head_sha","workflow","check","job_ref","step_ref","expected_step_name")} for b in out if b["ready_for_review"]],
         "advisory_only":True,"release_pass":False,"external_actions":0,"extra_llm_calls":0,
         "evidence_scope":"caller-supplied CI metadata only; reported head and OS label are not checkout or machine attestation; no test execution or runner reservation"}
    res["result_sha256"]=sha(res);return res
def describe(node_id):req(node_id==NODE);return {"id":NODE,"description":IDS[NODE],"advisory_only":True}
