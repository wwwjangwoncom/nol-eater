"""Raw protected checkout integrity gate. Advisory-only, supplied receipt."""
import hashlib,json,re
NODE="repo.checkout_integrity.v1"
IDS={NODE:"Verify pinned Git raw blob and checkout bytes; classify CRLF-only mismatch"}
MAX=2**53-1
def req(ok):
    if not ok:raise ValueError("Invalid bounded checkout receipt")
def exact(x,keys):req(type(x) is dict and set(x)==set(keys.split()))
def arr(x,n):req(type(x) is list and len(x)<=n);return x
def num(x,l=0,h=MAX):req(type(x) in (int,float) and l<=x<=h and int(x)==x);return int(x)
def mat(x,p):req(type(x) is str and re.fullmatch(p,x) is not None);return x
def dig(x,n=64):return mat(x,r"[0-9a-f]{%d}"%n)
def enum(x,values):req(type(x) is str and x in values);return x
def bool_(x):req(type(x) is bool);return x
def opt(x,f):return None if x is None else f(x)
def path(x):
    mat(x,r"[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*")
    req(len(x)<=512 and all(s not in (".","..") and s.lower()!=".git" and not s.endswith(".") and not re.fullmatch(r"(?i)(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\..*)?",s) for s in x.split("/")))
    return x
def sha(x):return hashlib.sha256(json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()).hexdigest()
def run(node_id,d):
    req(node_id==NODE);exact(d,"expected_commit actual_commit core_autocrlf core_eol source_verified entries")
    want=dig(d["expected_commit"],40);actual=opt(d["actual_commit"],lambda x:dig(x,40))
    autocrlf=enum(d["core_autocrlf"],("false","true","input","unknown"));eol=enum(d["core_eol"],("lf","crlf","native","unknown"));source=bool_(d["source_verified"])
    rows=[];seen=set()
    for x in arr(d["entries"],128):
        exact(x,"path expected_sha256 git_blob_sha256 git_mode git_size worktree_kind worktree_sha256 worktree_size lf_normalized_sha256 lf_normalized_size crlf_count bare_cr_count utf8_text receipt_sha256")
        p=path(x["path"]);req(p.lower() not in seen);seen.add(p.lower())
        expected=dig(x["expected_sha256"]);gitsha=opt(x["git_blob_sha256"],dig);mode=opt(x["git_mode"],lambda z:enum(z,("100644","100755","120000","160000","040000")))
        gs=opt(x["git_size"],num);kind=enum(x["worktree_kind"],("regular","missing","symlink","other"));ws=opt(x["worktree_sha256"],dig);size=opt(x["worktree_size"],num)
        lf=opt(x["lf_normalized_sha256"],dig);ls=opt(x["lf_normalized_size"],num);crlf=opt(x["crlf_count"],num);bare=opt(x["bare_cr_count"],num);utf=x["utf8_text"];req(utf is None or type(utf) is bool)
        req((gitsha is None)==(gs is None));req(mode is not None or gitsha is None)
        req(kind=="regular" or all(v is None for v in (ws,size,lf,ls,crlf,bare,utf)))
        req(kind!="regular" or ws is not None and size is not None and utf is not None)
        req(utf is True or all(v is None for v in (lf,ls,crlf,bare)))
        if utf is True:req(all(v is not None for v in (lf,ls,crlf,bare)) and ls==size-crlf and crlf*2+bare<=size)
        rec={"path":p,"expected_sha256":expected,"git_blob_sha256":gitsha,"git_mode":mode,"git_size":gs,"worktree_kind":kind,"worktree_sha256":ws,"worktree_size":size,"lf_normalized_sha256":lf,"lf_normalized_size":ls,"crlf_count":crlf,"bare_cr_count":bare,"utf8_text":utf}
        valid=dig(x["receipt_sha256"])==sha(rec)
        if not valid or not source or actual!=want:st="HOLD";reason="receipt_source_or_commit_unverified"
        elif mode not in ("100644","100755"):st="HOLD";reason="git_path_not_regular_blob"
        elif gitsha!=expected:st="HOLD";reason="git_raw_blob_pin_mismatch"
        elif kind!="regular":st="HOLD";reason="worktree_missing_symlink_or_nonregular"
        elif ws==expected and size==gs:st="RAW_MATCH";reason="supplied_raw_git_and_worktree_hashes_equal_pin"
        elif utf is True and lf==expected and ls==gs and crlf>0 and bare==0 and size==gs+crlf:st="LINE_ENDING_ONLY";reason="supplied_crlf_to_lf_normalized_hash_equals_pin"
        else:st="HOLD";reason="worktree_raw_mismatch_not_proven_crlf_only"
        rows.append({"path":p,"expected_sha256":expected,"git_blob_sha256":gitsha,"worktree_sha256":ws,"status":st,"reason":reason,"receipt_matched":valid})
    req(bool(rows));rows.sort(key=lambda r:r["path"]);raw=all(r["status"]=="RAW_MATCH" for r in rows)
    ready=raw and autocrlf=="false" and eol in ("lf","native")
    out={"node":NODE,"expected_commit":want,"actual_commit":actual,"core_autocrlf":autocrlf,"core_eol":eol,"source_verified":source,"entries":rows,"raw_integrity_ok":raw,"checkout_ready":ready,"remedy":{"operation":"fresh_isolated_clone_review_only","git_clone_config":["-c","core.autocrlf=false","clone","--config","core.autocrlf=false","--no-hardlinks","--no-checkout"],"checkout_exact_commit":want,"check_attributes":True,"reverify_raw_pins":True,"modify_existing_protected_files":False},"evidence_scope":"caller supplied raw byte observations; no automatic checkout or file repair","advisory_only":True,"external_actions":0,"extra_llm_calls":0}
    out["result_sha256"]=sha(out);return out
def describe(node_id):req(node_id==NODE);return {"id":NODE,"description":IDS[NODE],"advisory_only":True}