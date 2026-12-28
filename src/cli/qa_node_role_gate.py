"""Declared one-role metadata gate; never a proof of arbitrary code semantics."""
import hashlib,json,re
NODE="qa.node_role_gate.v1"
IDS={NODE:"Check declared leaf responsibility and typed composite boundaries"}
CATS=("file","network","process","state","env","time","random","llm")
def req(ok):
    if not ok:raise ValueError("Invalid bounded node role evidence")
def obj(x,keys):req(type(x) is dict and set(x)==set(keys.split()))
def arr(x,n):req(type(x) is list and len(x)<=n);return x
def token(x):req(type(x) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.:@^+-]{0,119}",x));return x
def node(x):req(type(x) is str and re.fullmatch(r"[a-z][a-z0-9_.-]{1,120}\.v1",x));return x
def digest(x):req(type(x) is str and re.fullmatch(r"[a-f0-9]{64}",x));return x
def sha(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(",",":"),allow_nan=False).encode()).hexdigest()
def boolean(x):req(type(x) is bool);return x
def ports(x):
    d={}
    for p in arr(x,32):
        obj(p,"name type");n=token(p["name"]);req(n not in d);d[n]=token(p["type"])
    return d
def caps(x):obj(x," ".join(CATS));return {k:boolean(x[k]) for k in CATS}
def describe(i):
    req(i==NODE);return {"id":i,"description":IDS[i],"version":"1.0.0","capabilities":{"network":False,"file":False,"process":False,"state":False,"llm":False}}
def run(i,x):
    req(i==NODE);obj(x,"descriptor declaration review");d=x["descriptor"];req(type(d) is dict and len(d)<=32)
    ident=node(d.get("id"));source=d.get("source_sha256");req(source is None or type(source) is str);source=digest(source) if source else None
    a=x["declaration"];review=x["review"];reasons=[];kind=None;count=None;role=None;effect=None;declhash=None
    if a is None:reasons.append("DECLARATION_MISSING")
    else:
        req(type(a) is dict);kind=a.get("kind");req(kind in ("leaf","composite"));declhash=sha(a)
        if kind=="leaf":
            obj(a,"kind mode roles operations effect capabilities inputs outputs")
            ins=ports(a["inputs"]);outs=ports(a["outputs"])
            roles=[token(v) for v in arr(a["roles"],16)];ops=[token(v) for v in arr(a["operations"],16)]
            req(len(set(roles))==len(roles) and len(set(ops))==len(ops))
            if len(roles)!=1:reasons.append("LEAF_ROLE_COUNT")
            if len(ops)!=1:reasons.append("LEAF_OPERATION_COUNT")
            role=roles[0] if len(roles)==1 else None;count=len(ops)
            mode=a["mode"];effect=a["effect"];req(mode in ("pure","advisory","host") and effect in ("pure",*CATS))
            actual=caps(a["capabilities"]);active=[k for k in CATS if actual[k]]
            if mode=="pure" and (effect!="pure" or active):reasons.append("PURE_EFFECT_MISMATCH")
            if mode=="advisory" and active:reasons.append("ADVISORY_EFFECT_EXECUTION")
            if mode=="host" and (effect=="pure" or active!=[effect]):reasons.append("HOST_EFFECT_MISMATCH")
            observed=d.get("capabilities")
            if observed is None:reasons.append("DESCRIPTOR_CAPABILITIES_MISSING")
            else:
                req(type(observed) is dict and len(observed)<=24 and all(type(v) is bool for v in observed.values()))
                if any(k not in CATS or actual[k]!=v for k,v in observed.items()) or any(observed.get(k) is not True for k in active):reasons.append("DESCRIPTOR_CAPABILITIES_MISMATCH")
        else:
            obj(a,"kind nodes edges inputs outputs")
            # Composite boundary ports are explicitly mapped to verified constituent ports.
            ns={};count=0
            for c in arr(a["nodes"],64):
                obj(c,"id source_sha256 expected_source_sha256 gate_result_sha256 gate_status identity_verified inputs outputs")
                n=node(c["id"]);req(n!=ident and n not in ns)
                same=digest(c["source_sha256"])==digest(c["expected_source_sha256"]);verified=boolean(c["identity_verified"])
                if not same or not verified:reasons.append("CONSTITUENT_IDENTITY_UNVERIFIED")
                if c["gate_result_sha256"] is None or c["gate_status"]!="PASS_METADATA":reasons.append("CONSTITUENT_GATE_UNVERIFIED")
                if c["gate_result_sha256"] is not None:digest(c["gate_result_sha256"])
                req(c["gate_status"] in ("PASS_METADATA","HOLD","UNKNOWN"));ns[n]=(ports(c["inputs"]),ports(c["outputs"]))
            count=len(ns);req(count>=1)
            followers={n:set() for n in ns};incoming={n:0 for n in ns};drivers=set();edges=set()
            for e in arr(a["edges"],256):
                obj(e,"from_node from_port to_node to_port");f=node(e["from_node"]);t=node(e["to_node"]);fp=token(e["from_port"]);tp=token(e["to_port"])
                key=(f,fp,t,tp);req(key not in edges);edges.add(key)
                if f not in ns or t not in ns or f==t or fp not in ns[f][1] or tp not in ns[t][0]:reasons.append("COMPOSITE_EDGE_INVALID");continue
                if ns[f][1][fp]!=ns[t][0][tp]:reasons.append("COMPOSITE_PORT_TYPE_MISMATCH")
                if (t,tp) in drivers:reasons.append("COMPOSITE_MULTIPLE_DRIVERS")
                drivers.add((t,tp))
                if t not in followers[f]:followers[f].add(t);incoming[t]+=1
            frontier=[n for n in ns if incoming[n]==0];visited=0
            while frontier:
                f=frontier.pop();visited+=1
                for t in followers[f]:
                    incoming[t]-=1
                    if incoming[t]==0:frontier.append(t)
            if visited!=count:reasons.append("COMPOSITE_CYCLE")
            for direction,idx in (("inputs",0),("outputs",1)):
                boundary=set()
                for p in arr(a[direction],32):
                    obj(p,"name type node_id port");n=token(p["name"]);req(n not in boundary);boundary.add(n);ty=token(p["type"]);nd=node(p["node_id"]);pn=token(p["port"])
                    if nd not in ns or ns[nd][idx].get(pn)!=ty:reasons.append("COMPOSITE_BOUNDARY_TYPE_MISMATCH")
                    if idx==0:
                        if (nd,pn) in drivers:reasons.append("COMPOSITE_MULTIPLE_DRIVERS")
                        drivers.add((nd,pn))
            if any((n,p) not in drivers for n,(inp,_) in ns.items() for p in inp):reasons.append("COMPOSITE_INPUT_UNWIRED")
    if source is None:reasons.append("SOURCE_PIN_MISSING")
    if review is None:reasons.append("SEMANTIC_REVIEW_MISSING")
    else:
        obj(review,"status source_sha256 declaration_sha256 evidence_sha256")
        req(review["status"] in ("verified","unverified"));rs=digest(review["source_sha256"]);rd=digest(review["declaration_sha256"]);digest(review["evidence_sha256"])
        if review["status"]!="verified":reasons.append("SEMANTIC_REVIEW_UNVERIFIED")
        if rs!=source or rd!=declhash:reasons.append("REVIEW_PIN_MISMATCH")
    value={"status":"HOLD" if reasons else "PASS_METADATA","node_id":ident,"kind":kind,"role":role,"effect":effect,"operation_or_constituent_count":count,"declaration_sha256":declhash,"reasons":sorted(set(reasons)),"evidence_scope":"caller-supplied declaration and reviewed hash binding; no semantic proof or independent attestation","semantic_single_role_proven":False,"external_actions":0,"extra_llm_calls":0}
    return {**value,"result_sha256":sha(value)}
