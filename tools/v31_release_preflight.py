"""V3.1 read-only preflight. Does not modify or bypass original v3.release p20."""
import argparse, hashlib, json, pathlib, re, subprocess, sys, time

ROOT=pathlib.Path(__file__).resolve().parents[1]
BASE="c39ede2a176ba0d503407375e493b26c299b007c"
BRANCH="feat/v3.1-completion"
GRADER="src/grader/grader_worker.mjs"
GRADER_SHA="16bfda027a3ddbf27634c1bc19e044d8105df149a62517d4d360f9c9c5b21208"
PROTECTED=("03b","NOL_TASK","src/grader","frontend","fixtures/patec_1000.jsonl","fixtures/gold.jsonl","reports/patec-3way-proof")
DOCS=("docs","README.md")
LANGS={"python","js","rust","cpp"}
DIGEST=re.compile(r"[0-9a-f]{64}\Z")

def require(condition,message):
    if not condition: raise ValueError(message)

def sha(data): return hashlib.sha256(data).hexdigest()

def git(*args):
    return subprocess.check_output(["git",*args],cwd=ROOT)

def names(*args):
    return sorted(x.decode("utf-8") for x in git(*args).split(b"\0") if x)

def changed(paths):
    return sorted(set(names("diff","--no-ext-diff","--name-only","-z",BASE,"--",*paths)+names("ls-files","--others","--exclude-standard","-z","--",*paths)))

def read_json(path):
    def unique(pairs):
        d=dict(pairs); require(len(d)==len(pairs),"DUPLICATE_JSON_KEY"); return d
    return json.loads(path.read_bytes().decode("utf-8"),object_pairs_hook=unique,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError("NONFINITE")))

def safe_file(root, relative):
    require(isinstance(relative,str) and bool(relative) and "\\" not in relative and ":" not in relative,"BAD_RECEIPT_PATH")
    p=pathlib.PurePosixPath(relative)
    require(not p.is_absolute() and ".." not in p.parts,"BAD_RECEIPT_PATH")
    candidate=(root / relative).resolve()
    require(candidate.is_relative_to(root.resolve()) and candidate.is_file(),"MISSING_RECEIPT")
    return candidate

def receipt_count(obj):
    if isinstance(obj,dict):
        if "languages" in obj:
            langs=obj["languages"]; gate=obj.get("gate",{})
            require(isinstance(langs,dict) and set(langs)==LANGS and gate.get("status")=="PASS" and gate.get("verified")==4,"PARITY_GATE")
            for item in langs.values():
                require(item.get("exit_code")==0 and isinstance(item.get("output_sha256"),str) and DIGEST.fullmatch(item["output_sha256"]),"PARITY_RECEIPT")
            require({item["output_sha256"] for item in langs.values()}=={gate.get("output_sha256")},"PARITY_MISMATCH")
            return 1
        return sum(receipt_count(x) for x in obj.values())
    if isinstance(obj,list): return sum(receipt_count(x) for x in obj)
    return 0

def verify_fresh(root, manifest, candidate, docs):
    require(manifest.get("base_commit")==BASE and manifest.get("branch")==BRANCH and manifest.get("candidate_commit")==candidate,"MANIFEST_IDENTITY_MISMATCH")
    require(manifest.get("approved_changed_docs")==docs,"DOC_ALLOWLIST_MISMATCH")
    start=manifest.get("verification_started_ns"); end=manifest.get("verification_completed_ns")
    require(type(start) is int and type(end) is int and 0<start<end<=time.time_ns(),"INVALID_VERIFICATION_WINDOW")
    rows=manifest.get("receipts")
    require(isinstance(rows,list) and len(rows)==19 and all(isinstance(r,dict) for r in rows),"MISSING_FRESH_RECEIPTS")
    require({r.get("phase") for r in rows}==set(range(1,20)),"PHASE_SET_MISMATCH")
    counts={}
    for r in rows:
        phase=r["phase"]; require(type(phase) is int and r.get("exit_code")==0,"FAILED_PHASE")
        path=safe_file(root,f"verification/v3/p{phase}.json")
        log=safe_file(root,r.get("log_path"))
        for f,key in ((path,"receipt_sha256"),(log,"log_sha256")):
            require(start<=f.stat().st_mtime_ns<=end,"STALE_RECEIPT_OR_LOG")
            require(sha(f.read_bytes())==r.get(key),"RECEIPT_OR_LOG_HASH_MISMATCH")
        require(re.search(r"(?m)^PASS "+str(phase)+r"\s*$",log.read_text(encoding="utf-8")) is not None,"NO_ACTUAL_PHASE_PASS_LOG")
        p=read_json(path)
        require(p.get("phase")==phase and p.get("status")=="PASS","PHASE_STATUS_MISMATCH")
        count=receipt_count(p)
        require(count>0,"NO_PARITY_RECEIPT")
        counts[str(phase)]=count
    return counts

def preflight(manifest_path=None,approved_manifest_sha256=None):
    result={"status":"HOLD","branch_expected":BRANCH,"base_commit":BASE,"legacy_p20_untouched":True,
            "notes":"No bundle, deployment, tag, push or publication is performed."}
    try:
        result["branch"]=git("branch","--show-current").decode().strip()
        candidate=git("rev-parse","HEAD").decode().strip(); result["candidate_commit"]=candidate
        result["changed_docs"]=changed(DOCS)
        require(result["branch"]==BRANCH,"WRONG_BRANCH")
        subprocess.run(["git","merge-base","--is-ancestor",BASE,candidate],cwd=ROOT,check=True,capture_output=True)
        result["protected_changed_paths"]=changed(PROTECTED)
        require(not result["protected_changed_paths"],"PROTECTED_PATH_CHANGED")
        tracked=names("ls-tree","-r","--name-only","-z",BASE,"--",*PROTECTED)
        for name in tracked:
            require(git("show",BASE+":"+name)==safe_file(ROOT,name).read_bytes(),"PROTECTED_RAW_BYTES_CHANGED")
        result["protected_raw_file_count"]=len(tracked)
        require(sha(safe_file(ROOT,GRADER).read_bytes())==GRADER_SHA,"GRADER_SHA_MISMATCH")
        result["grader_sha256"]=GRADER_SHA
        # All implementation paths must match candidate commit. Fresh receipt artifacts
        # are the only permitted worktree modifications during this read-only gate.
        other=names("diff","--no-ext-diff","--name-only","-z","HEAD","--")
        require(all(x.startswith("verification/v3/") for x in other),"UNCOMMITTED_CANDIDATE_CHANGES")
        require(manifest_path is not None and isinstance(approved_manifest_sha256,str) and DIGEST.fullmatch(approved_manifest_sha256),"EXACT_APPROVED_MANIFEST_SHA_REQUIRED")
        manifest_path=pathlib.Path(manifest_path)
        require(sha(manifest_path.read_bytes())==approved_manifest_sha256,"APPROVED_MANIFEST_SHA_MISMATCH")
        result["approved_manifest_sha256"]=approved_manifest_sha256
        manifest=read_json(manifest_path)
        allowed_artifacts={r.get("log_path") for r in manifest.get("receipts",[]) if isinstance(r,dict)}
        if manifest_path.resolve().is_relative_to(ROOT): allowed_artifacts.add(manifest_path.resolve().relative_to(ROOT).as_posix())
        untracked=names("ls-files","--others","--exclude-standard","-z")
        require(all(x.startswith("verification/v3/") and x.endswith((".json",".csv",".md")) or x in allowed_artifacts and x.endswith((".log",".txt",".json")) for x in untracked),"UNTRACKED_CANDIDATE_CHANGES")
        result["receipt_counts"]=verify_fresh(ROOT,manifest,candidate,result["changed_docs"])
        result["status"]="PASS"
    except (OSError,ValueError,TypeError,KeyError,AttributeError,subprocess.CalledProcessError) as e:
        result["reason"]=str(e) if isinstance(e,ValueError) else type(e).__name__
    return result

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--manifest",type=pathlib.Path)
    p.add_argument("--approve-sha256")
    a=p.parse_args()
    r=preflight(a.manifest,a.approve_sha256)
    print(json.dumps(r,ensure_ascii=True,sort_keys=True,indent=2))
    sys.exit(0 if r["status"]=="PASS" else 2)
