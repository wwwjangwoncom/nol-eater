"""External resource reference index and attachment receipt reducer; no transport or I/O."""
import hashlib,json,re
NODE="universe.resource_index.v1"
IDS={NODE:"Index resource references and verify local/remote attachment lifecycle receipts"}
QA_PIN="703b6a5cae4a13d12d957f20496f791bf60e14508457a564d64b1e9ab75b0b99"
def req(x):
    if not x:raise ValueError("Invalid bounded resource index")
def obj(x,k):req(type(x) is dict and set(x)==set(k.split()))
def arr(x,n):req(type(x) is list and len(x)<=n);return x
def digest(x):req(type(x) is str and re.fullmatch("[a-f0-9]{64}",x));return x
def num(x):req(type(x) in (int,float) and 0<=x<=2**53-1 and int(x)==x);return int(x)
def bool_(x):req(type(x) is bool);return x
def token(x):req(type(x) is str and re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:/-]{0,199}",x) and all(p not in (".","..","") for p in x.split("/")));return x
def label(x):req(type(x) is str and 1<=len(x)<=256 and not any(ord(c)<32 or 0xd800<=ord(c)<=0xdfff for c in x));return x
def safe_path(x):
    req(type(x) is str and len(x)<=240 and re.fullmatch(r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*",x))
    req(all(p not in (".","..") and not p.endswith(".") and p.lower()!=".git" and not re.fullmatch(r"(?i)(con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?",p) for p in x.split("/")));return x
def sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def stable_id(provider,id):return "resource."+sha([provider,id])
def describe(i):req(i==NODE);return {"id":i,"description":IDS[i],"version":"1.0.0","capabilities":{"file":False,"network":False,"process":False,"state":False,"llm":False}}
def resource(x):
    obj(x,"provider external_id kind parent_external_id label sha256 size available source_verified trust visibility")
    p=token(x["provider"]);req(re.fullmatch("[a-z][a-z0-9_.-]{0,63}",p));e=token(x["external_id"])
    kind=x["kind"];req(kind in ("folder","file","artifact","connector","node","host"))
    parent=None if x["parent_external_id"] is None else token(x["parent_external_id"]);req(parent!=e)
    h=None if x["sha256"] is None else digest(x["sha256"]);size=None if x["size"] is None else num(x["size"])
    a=x["available"];req(a is None or type(a) is bool);v=bool_(x["source_verified"]);t=x["trust"];req(t in ("user_pinned","signed","owner_metadata","unknown"))
    vis=x["visibility"];req(vis in ("owner_only","public","unknown"))
    return {"id":stable_id(p,e),"provider":p,"external_id":e,"kind":kind,"parent_id":None if parent is None else stable_id(p,parent),"label":label(x["label"]),"sha256":h,"size":size,"available":a,"source_verified":v,"trust":t,"visibility":vis}

# Externally generated Carbon Low verifier is appended verbatim below.

def verify_receipt(resource, receipt):
    obj(resource, 'kind available source_verified trust sha256 size id')
    req(isinstance(resource['id'], str) and len(resource['id']) > 0)
    kind = resource['kind']
    req(isinstance(kind, str) and len(kind) > 0)
    avail = resource['available']
    if avail is not None:
        avail = bool_(avail)
    src_ver = bool_(resource['source_verified'])
    trust = resource['trust']
    req(trust in ('user_pinned', 'signed', 'owner_metadata', 'unknown'))
    exp_sha = None if resource['sha256'] is None else digest(resource['sha256'])
    exp_size = None if resource['size'] is None else num(resource['size'])
    if exp_size is not None:
        req(exp_size >= 0)
    reasons = set()
    if kind not in ('file', 'artifact'):
        reasons.add('RESOURCE_NOT_MATERIALIZABLE')
    if avail is not True:
        reasons.add('RESOURCE_UNAVAILABLE')
    if not src_ver or trust not in ('user_pinned', 'signed'):
        reasons.add('SOURCE_UNTRUSTED')
    if exp_sha is None or exp_size is None:
        reasons.add('EXPECTED_BYTES_UNKNOWN')
    if receipt is None:
        reasons.add('DOWNLOAD_NOT_APPROVED_OR_VERIFIED')
        return sorted(reasons)
    obj(receipt, 'resource_id approved host_verified completed observed_sha256 observed_size approved_sha256 logical_path qa_value qa_result_sha256 qa_source_sha256')
    rid = receipt['resource_id']
    req(isinstance(rid, str) and len(rid) > 0)
    approved = bool_(receipt['approved'])
    host_ver = bool_(receipt['host_verified'])
    completed = bool_(receipt['completed'])
    obs_sha = digest(receipt['observed_sha256'])
    obs_size = num(receipt['observed_size'])
    req(obs_size >= 0)
    app_sha = digest(receipt['approved_sha256'])
    safe_path(receipt['logical_path'])
    qa_val = receipt['qa_value']
    obj(qa_val, 'valid missing unexpected mismatch matched')
    qa_valid = bool_(qa_val['valid'])
    qa_missing = qa_val['missing']
    qa_unexpected = qa_val['unexpected']
    qa_mismatch = qa_val['mismatch']
    req(isinstance(qa_missing, list) and isinstance(qa_unexpected, list) and isinstance(qa_mismatch, list))
    for lst in (qa_missing, qa_unexpected, qa_mismatch):
        for item in lst:
            req(isinstance(item, str))
    qa_matched = num(qa_val['matched'])
    req(qa_matched >= 0)
    norm_qa = {'valid': qa_valid, 'missing': qa_missing, 'unexpected': qa_unexpected, 'mismatch': qa_mismatch, 'matched': qa_matched}
    qa_res_sha = digest(receipt['qa_result_sha256'])
    qa_src_sha = digest(receipt['qa_source_sha256'])
    if rid != resource['id']:
        reasons.add('RESOURCE_ID_MISMATCH')
    if not (approved and host_ver and completed):
        reasons.add('DOWNLOAD_NOT_APPROVED_OR_VERIFIED')
    if exp_sha is None or exp_size is None or obs_sha != exp_sha or app_sha != exp_sha or obs_size != exp_size:
        reasons.add('BYTE_OR_PIN_MISMATCH')
    expected_qa = {'valid': True, 'missing': [], 'unexpected': [], 'mismatch': [], 'matched': 1}
    if norm_qa != expected_qa or qa_res_sha != sha(norm_qa) or qa_src_sha != QA_PIN:
        reasons.add('QA_RECEIPT_INVALID')
    return sorted(reasons)

def material_receipt_view(r):return {k:r[k] for k in ("kind","available","source_verified","trust","sha256","size","id")}
def verify_remote(r,receipt,nodes):
    if receipt is None:return ["REMOTE_EXECUTOR_UNVERIFIED"]
    obj(receipt,"resource_id version_sha256 executor_id executor_source_sha256 route_id route_verified authorization_verified host_available operation")
    rid=token(receipt["resource_id"]);v=digest(receipt["version_sha256"]);eid=token(receipt["executor_id"]);ep=digest(receipt["executor_source_sha256"]);route=token(receipt["route_id"]);operation=token(receipt["operation"])
    verified=bool_(receipt["route_verified"]);approved=bool_(receipt["authorization_verified"]);available=bool_(receipt["host_available"]);reasons=[];host=nodes.get(eid)
    if r["available"] is not True or not r["source_verified"] or r["trust"] not in ("user_pinned","signed"):reasons.append("REMOTE_RESOURCE_UNTRUSTED")
    if rid!=r["id"] or v!=r["sha256"]:reasons.append("REMOTE_VERSION_PIN_MISMATCH")
    if host is None or host["kind"] not in ("connector","host") or host["sha256"]!=ep or host["available"] is not True or not host["source_verified"] or host["trust"] not in ("user_pinned","signed") or host["conflict"]:reasons.append("REMOTE_EXECUTOR_UNVERIFIED")
    if not (verified and approved and available):reasons.append("REMOTE_ROUTE_UNAUTHORIZED_OR_UNAVAILABLE")
    if r["kind"]=="folder":reasons.append("REMOTE_RESOURCE_NOT_EXECUTABLE")
    return sorted(set(reasons))
def run(i,x):
    req(i==NODE);obj(x,"resources events");nodes={};edges={};logs=[];conflicts=set()
    for raw in arr(x["resources"],512):
        r=resource(raw);k=r["id"]
        if k in nodes:
            if r!=nodes[k]:conflicts.add(k);nodes[k]=min((nodes[k],r),key=sha)
        else:nodes[k]=r
    for k,r in nodes.items():
        r.update(conflict=k in conflicts,state="REFERENCE",materialized_artifact_id=None,materialized_receipt_sha256=None,fetch_pending=False,attachment_ids=[],holds=[])
        if r["conflict"]:r["holds"].append("IDENTITY_PROOF_CONFLICT")
        if r["available"] is not True:r["holds"].append("RESOURCE_UNAVAILABLE")
        if not r["source_verified"] or r["trust"]=="unknown":r["holds"].append("SOURCE_UNVERIFIED")
        if r["parent_id"] is not None:
            p=nodes.get(r["parent_id"])
            if p is None or p["kind"]!="folder" or p["provider"]!=r["provider"]:r["holds"].append("PARENT_REFERENCE_UNVERIFIED")
            else:
                e={"kind":"CONTAINS_REFERENCE","from":p["id"],"to":k,"receipt_sha256":None};edges[sha(e)]=e
    # Detect parent cycles without treating a visual hierarchy as installation.
    for k,r in nodes.items():
        seen={k};p=r["parent_id"]
        while p in nodes:
            if p in seen:r["holds"].append("PARENT_REFERENCE_CYCLE");break
            seen.add(p);p=nodes[p]["parent_id"]
    for k in nodes:
        if "PARENT_REFERENCE_CYCLE" in nodes[k]["holds"]:
            for h in [h for h,e in edges.items() if e["kind"]=="CONTAINS_REFERENCE" and e["to"]==k]:del edges[h]
    events=arr(x["events"],512);unique={}
    for ev in events:
        obj(ev,"event_id action resource_id target approved receipt qa_input_sha256")
        eid=token(ev["event_id"]);a=ev["action"];req(a in ("FETCH_REQUEST","MATERIALIZE","REUSE_LOCAL","ATTACH_LOCAL","ATTACH_REMOTE","DETACH"))
        k=token(ev["resource_id"]);t=None if ev["target"] is None else token(ev["target"]);app=bool_(ev["approved"]);q=None if ev["qa_input_sha256"] is None else digest(ev["qa_input_sha256"])
        if eid in unique:
            if unique[eid]!=ev:raise ValueError("Conflicting event id")
            continue
        unique[eid]=ev;r=nodes.get(k);reasons=[]
        if r is None:reasons=["RESOURCE_UNKNOWN"]
        elif r["conflict"]:reasons=["IDENTITY_PROOF_CONFLICT"]
        elif r["holds"] and a!="DETACH":reasons=list(r["holds"])
        elif not app:reasons=["ACTION_NOT_APPROVED"]
        elif a=="FETCH_REQUEST":
            req(t is None and ev["receipt"] is None and q is None)
            if r["kind"] not in ("file","artifact") or r["available"] is not True:reasons=["RESOURCE_NOT_FETCHABLE"]
            elif r["materialized_artifact_id"] is None:r["fetch_pending"]=True
        elif a=="MATERIALIZE":
            req(t is None);reasons=verify_receipt(material_receipt_view(r),ev["receipt"])
            if ev["receipt"] is not None:
                p=ev["receipt"]["logical_path"];h=r["sha256"];size=r["size"]
                bound={"expected":[{"name":p,"size":size,"sha256":h}],"observed":[{"name":p,"size":num(ev["receipt"]["observed_size"]),"sha256":ev["receipt"]["observed_sha256"]}]}
                if q!=sha(bound):reasons.append("QA_INPUT_BINDING_MISMATCH")
            if not reasons:
                r["materialized_artifact_id"]="artifact."+sha([r["sha256"],r["size"]]);r["materialized_receipt_sha256"]=sha(ev["receipt"]);r["fetch_pending"]=False
        elif a=="REUSE_LOCAL":
            req(t is not None and ev["receipt"] is None and q is None);other=nodes.get(t)
            if r["kind"] not in ("file","artifact") or r["available"] is not True or not r["source_verified"] or r["trust"] not in ("user_pinned","signed") or r["sha256"] is None or r["size"] is None or other is None or other["conflict"] or other["materialized_artifact_id"] is None or (r["sha256"],r["size"])!=(other["sha256"],other["size"]):reasons=["REUSE_PIN_OR_MATERIALIZATION_MISMATCH"]
            else:r["materialized_artifact_id"]=other["materialized_artifact_id"];r["materialized_receipt_sha256"]=other["materialized_receipt_sha256"];r["fetch_pending"]=False
        elif a in ("ATTACH_LOCAL","ATTACH_REMOTE"):
            req(t is not None and q is None)
            if a=="ATTACH_LOCAL":
                req(ev["receipt"] is None)
                if r["materialized_artifact_id"] is None:reasons=["LOCAL_MATERIALIZATION_UNVERIFIED"]
                pin=r["materialized_receipt_sha256"]
            else:reasons=verify_remote(r,ev["receipt"],nodes);pin=None if ev["receipt"] is None else sha(ev["receipt"])
            if t not in nodes or t==k or nodes[t]["conflict"] or nodes[t]["available"] is not True or not nodes[t]["source_verified"] or nodes[t]["sha256"] is None or nodes[t]["kind"] not in ("node","artifact","connector","host"):
                reasons.append("ATTACH_TARGET_UNVERIFIED")
            if not reasons:
                e={"kind":"LOCAL_ATTACHED" if a=="ATTACH_LOCAL" else "REMOTE_EXEC_ATTACHED","from":k,"to":t,"receipt_sha256":pin};h=sha(e);edges[h]=e
        else:
            req(t is not None and ev["receipt"] is None and q is None)
            for h in [h for h,e in edges.items() if e["kind"] in ("LOCAL_ATTACHED","REMOTE_EXEC_ATTACHED") and e["from"]==k and e["to"]==t]:del edges[h]
        logs.append({"event_id":eid,"action":a,"resource_id":k,"state":"HOLD" if reasons else "ACCEPTED_METADATA","reasons":sorted(set(reasons)),"bytes_transferred":0,"remote_execution_performed":False})
    for k,r in nodes.items():
        es=[(h,e) for h,e in edges.items() if e["from"]==k and e["kind"]!="CONTAINS_REFERENCE"]
        r["attachment_ids"]=sorted(h for h,_ in es)
        if r["holds"]:r["state"]="HOLD"
        elif any(e["kind"]=="REMOTE_EXEC_ATTACHED" for _,e in es):r["state"]="REMOTE_EXEC_ATTACHED"
        elif es:r["state"]="LOCAL_ATTACHED"
        elif r["materialized_artifact_id"]:r["state"]="LOCAL_MATERIALIZED"
        elif r["fetch_pending"]:r["state"]="FETCH_PENDING"
        r["holds"]=sorted(set(r["holds"]))
    # Exact existing RegistryLodIndex snapshot shape; unknown asset hashes use a labeled
    # metadata-only pin. Layout is deterministic and is not a semantic relationship.
    graph_nodes=[]
    for k in sorted(nodes):
        r=nodes[k];h=r["sha256"] or sha({v:r[v] for v in ("id","provider","external_id","kind","label","size","source_verified","trust")});layout=sha([r["provider"],r["id"]])
        graph_nodes.append({"id":k,"x":int(layout[:6],16)%20000,"y":int(layout[6:12],16)%20000,"z":0,"source_sha256":h,"pin_scope":"RESOURCE_CONTENT_PIN" if r["sha256"] else "REFERENCE_METADATA_NOT_ASSET_PIN","group":r["provider"][:64],"function_name":r["label"][:64],"ports":{},"code_sha256":None,"result_sha256":None})
    graph_edges=[{"id":"edge."+h,"from":e["from"],"to":e["to"],"kind":e["kind"],"source_sha256":e["receipt_sha256"] or sha(e)} for h,e in sorted(edges.items())]
    graph={"revision":len(unique),"nodes":graph_nodes,"edges":graph_edges}
    value={"lod_snapshot":graph,"nodes":[nodes[k] for k in sorted(nodes)],"edges":[{"id":h,**edges[h]} for h in sorted(edges)],"events":logs,"reuse_first":["workflow_reuse","qa.verify.manifest.v1","plugin.cluster_verify.v1","repo.graph_index.v1"],"scope":"supplied resource metadata and host receipt checks; no independent transport, execution, deletion or credential access","external_actions":0,"bytes_transferred":0,"network_duration_ms":None,"remote_execution_performed":False,"runtime_extra_llm_calls":0}
    return {**value,"result_sha256":sha(value)}
