"""Deterministic explicit-metadata workflow routing; no persistence/model/API calls."""
import re
import unicodedata

REPEAT_THRESHOLD=2
class WorkflowError(ValueError):
    def __init__(self,code,message):
        super().__init__(message)
        self.code=code

def fail(code,message):
    raise WorkflowError(code,message)

def validate_workflow(meta):
    if not isinstance(meta,dict) or not {'signature','completed_runs'}<=meta.keys() or set(meta)-{'signature','completed_runs','locale'}:
        fail("WORKFLOW_SCHEMA","Workflow requires signature and completed_runs; locale optional")
    signature=meta["signature"]; count=meta["completed_runs"]; locale=meta.get("locale","en")
    if not isinstance(signature,str) or not re.fullmatch(r"[a-z0-9][a-z0-9._:-]{0,127}",signature):
        fail("WORKFLOW_SCHEMA","Explicit stable signature must be a bounded lowercase identifier")
    if type(count) not in (int,float) or not 0<=count<=1000000 or count!=int(count):
        fail("WORKFLOW_SCHEMA","completed_runs must be an integer from 0 to 1000000")
    if not isinstance(locale,str) or not re.fullmatch(r"[a-z]{2,8}(?:-[A-Za-z0-9]{2,8}){0,3}",locale):
        fail("WORKFLOW_SCHEMA","Invalid locale")
    return signature,int(count),"ko" if locale.lower().split("-")[0]=="ko" else "en"

def resolve_workflow(meta,verified_ids,requested_id="auto",candidate=None,catalog=None):
    signature,count,locale=validate_workflow(meta)
    if not isinstance(verified_ids,set) or not isinstance(requested_id,str):
        fail("WORKFLOW_SCHEMA","Invalid trusted registry or requested node")
    node_id=None;resolved_by=None
    if requested_id!="auto" and requested_id in verified_ids:
        if signature in verified_ids and signature!=requested_id:
            fail("WORKFLOW_CONFLICT","Requested node conflicts with verified workflow signature")
        node_id=requested_id;resolved_by="explicit_verified_id"
    elif signature in verified_ids:
        if requested_id!="auto" and requested_id!=signature:
            fail("WORKFLOW_CONFLICT","Requested node conflicts with verified workflow signature")
        node_id=signature;resolved_by="exact_verified_signature"
    semantic=semantic_review(candidate,catalog,verified_ids) if node_id is None and candidate is not None else None
    blocked=semantic is not None and semantic["status"]=="SEMANTIC_REVIEW_REQUIRED"
    suggestion=("놀이터에 추가할까요?" if locale=="ko" else "Add this as a reusable NOL-EATER node?") if node_id is None and not blocked and count>REPEAT_THRESHOLD else None
    out=dict(route="VERIFIED_REUSE" if node_id else "SEMANTIC_REVIEW_REQUIRED" if blocked else "FIRST_TIME_BUILD_REQUIRED",node_id=node_id,resolved_by=resolved_by,
                workflow_signature=signature,completed_runs=count,repeat_threshold=REPEAT_THRESHOLD,count_source="caller_metadata_unverified",
                node_suggestion=suggestion,extra_llm_calls=0,paid_calls_authorized=False)
    if semantic is not None: out["semantic_review"]=semantic
    return out

# ---- NOL-B19 optional semantic duplicate review: lexical, model-free, advisory; never executes or merges ----
METHOD="token_jaccard_bp_v1"
WEIGHTS=(("name",45),("tags",25),("description",30))  # percent weights, sum 100
DUPLICATE_SCORE_BP=7500; FIELD_STRONG_BP=5000; NEAR_SCORE_BP=4000
MAX_CATALOG=256; MAX_MATCHES=5; MAX_TAGS=16
_SIG=re.compile(r"[a-z0-9][a-z0-9._:-]{0,127}")
_KEYS={"name","tags","description","input_signature","output_signature"}

def _text(v,limit,required=False):
    if not isinstance(v,str) or len(v)>limit or (required and not v.strip()):
        fail("WORKFLOW_SCHEMA","Invalid semantic descriptor text field")
    return v

def _tokens(text):
    s=unicodedata.normalize("NFKC",unicodedata.normalize("NFKC",text).upper().lower())
    out=set();cur=[]
    for ch in s:
        if unicodedata.category(ch)[0] in "LN": cur.append(ch)
        elif cur: out.add("".join(cur));cur=[]
    if cur: out.add("".join(cur))
    aliases={"maker":"generator","builds":"build"}
    return frozenset(aliases.get(t,t) for t in out if t not in {"a","an","the"})

def _descriptor(d):
    if not isinstance(d,dict) or "name" not in d or set(d)-_KEYS:
        fail("WORKFLOW_SCHEMA","Invalid semantic descriptor: name required; only name,tags,description,input_signature,output_signature allowed")
    tags=d.get("tags",[])
    if not isinstance(tags,list) or len(tags)>MAX_TAGS: fail("WORKFLOW_SCHEMA","tags must be a list of at most 16 strings")
    tagtok=set()
    for t in tags: tagtok|=_tokens(_text(t,64))
    out=dict(name=_tokens(_text(d["name"],128,True)),tags=frozenset(tagtok),description=_tokens(_text(d.get("description",""),1024)))
    for k in ("input_signature","output_signature"):
        v=d.get(k)
        if v is not None and (not isinstance(v,str) or not _SIG.fullmatch(v)): fail("WORKFLOW_SCHEMA","Invalid "+k)
        out[k]=v
    return out

def _srt(items): return sorted(items,key=lambda x:x.encode("utf-8"))

def semantic_review(candidate,catalog,verified_ids):
    cand=_descriptor(candidate)
    if catalog is None: catalog=[]
    if not isinstance(catalog,list) or len(catalog)>MAX_CATALOG: fail("WORKFLOW_SCHEMA","Trusted catalog must be a list of at most 256 descriptors")
    seen=set();matches=[]
    for entry in catalog:
        if not isinstance(entry,dict) or not isinstance(entry.get("id"),str) or not _SIG.fullmatch(entry["id"]) or entry["id"] in seen or entry["id"] not in verified_ids:
            fail("WORKFLOW_SCHEMA","Catalog entries need unique verified ids")
        seen.add(entry["id"])
        d=_descriptor({k:v for k,v in entry.items() if k!="id"})
        fields={};missing=[];ev=[];total=0
        for f,w in WEIGHTS:
            a,b=cand[f],d[f]
            if not a or not b: missing.append(f);j=0
            else:
                j=len(a&b)*10000//len(a|b);ev.append("%s_shared=%s"%(f,",".join(_srt(a&b)[:8])))
            fields[f]=j;total+=w*j
        score=total//100
        sig_ok=all(cand[k] is not None and cand[k]==d[k] for k in ("input_signature","output_signature"))
        strong=sum(1 for f in fields if fields[f]>=FIELD_STRONG_BP)
        clear=sig_ok and not missing and score>=DUPLICATE_SCORE_BP and strong>=2
        if score<NEAR_SCORE_BP: continue
        matches.append(dict(id=entry["id"],score_bp=score,field_scores_bp=fields,signature_compatible=sig_ok,
                            missing_evidence=missing,clear_duplicate=clear,evidence=ev))
    matches.sort(key=lambda m:(-m["score_bp"],m["id"]))
    ids=[m["id"] for m in matches if m["clear_duplicate"]]
    return dict(status="SEMANTIC_REVIEW_REQUIRED" if ids else "NO_CLEAR_DUPLICATE",method=METHOD,model_calls=0,
                claim="lexical_overlap_not_semantic_equivalence",candidate_ids=ids,matches=matches[:MAX_MATCHES],
                action="reuse_explicit_verified_id_or_explicit_build_decision" if ids else None)
