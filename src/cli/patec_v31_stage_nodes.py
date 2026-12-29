"""Pure V3.1 recovery stages, pinned AST functions; no state writes."""
import ast
import hashlib
import json
import pathlib
import re
import types
import patec_3way as strict

ROOT=pathlib.Path(__file__).resolve().parents[2]
FILES={
 "patec_v31_recovery.py":"6b790dd4f2035fda149d448fba60967833f5fa4bc9057e0cd0fc8862405bf74c",
 "patec_v31_candidate.py":"18d4d6961452b8ad9f671fda97d1d3d5de362dc4c5728260ca40ee24f7ce4465",
 "patec_v3_recovery.py":"219405416129125c7dd43349de077cdcea2a1dc005fff61a95c30c6d80fb80c2",
}
VERSION="patec.v31.recovery.v1"
IDS=["p_bench.recovery_classify.v1","p_bench.recovery_propose.v1","p_bench.recovery_dry_run.v1","p_bench.recovery_plan.v1","p_bench.recovery_replay.v1"]
ROLES=["classify strict baseline","propose exact format transformations","verify candidate contract and dry run","build exact approval plan","select locked policies and replay validated candidates"]
KEYS=[{"records"},{"classified"},{"classified","proposals"},{"records","registry"},{"classified","checked","registry"}]

def load_pure():
    # Load only pinned function definitions and model regex constants, not
    # import statements, sys.path changes or persistence entrypoints.
    raw={}
    for name,pin in FILES.items():
        file=ROOT/"tools"/name
        if file.is_symlink(): raise ValueError("recovery source symlink")
        blob=file.read_bytes()
        if hashlib.sha256(blob).hexdigest()!=pin: raise ValueError("recovery source pin mismatch")
        raw[name]=blob
    strict_file=ROOT/"src/cli/patec_3way.py"
    if strict_file.is_symlink(): raise ValueError("strict source symlink")
    strict_sha=hashlib.sha256(strict_file.read_bytes()).hexdigest()
    ns={"json":json,"hashlib":hashlib,"re":re,"strict":strict,"VERSION":VERSION}
    def define(file,names,constants=()):
        tree=ast.parse(raw[file].decode("utf-8-sig"))
        selected=[]
        for n in tree.body:
            if isinstance(n,ast.FunctionDef) and n.name in names:selected.append(n)
            elif isinstance(n,ast.Assign) and len(n.targets)==1 and isinstance(n.targets[0],ast.Name) and n.targets[0].id in constants:selected.append(n)
        exec(compile(ast.Module(body=selected,type_ignores=[]),file,"exec"),ns)
    define("patec_v3_recovery.py",{"digest"})
    define("patec_v31_candidate.py",{"candidate"},{"_KEY_RE","_VAL_RE"})
    ns["model_candidate"]=ns.pop("candidate")
    define("patec_v31_recovery.py",{"classify","independent_candidate","candidate","propose","dry_run","plan","selective_reexecute"})
    pin=ns["digest"]({"patec_v31_recovery.py":FILES["patec_v31_recovery.py"],"patec_v31_candidate.py":FILES["patec_v31_candidate.py"],"patec_3way.py":strict_sha})
    ns["source_pin"]=lambda:pin
    return ns

def describe(node_id):
    i=IDS.index(node_id)
    return {"role":ROLES[i],"version":1,"input":dict.fromkeys(sorted(KEYS[i]),"JSON"),"graph_refs":[],"side_effects":False,"policy":"Pure computation; explicit filesystem relock is separate CLI"}

def run(node_id,data):
    i=IDS.index(node_id)
    if not isinstance(data,dict) or set(data)!=KEYS[i]:raise ValueError("schema")
    ns=load_pure()
    def classify(records):return ns["classify"](records)
    def check_classified(rows):
        if not isinstance(rows,list) or any(not isinstance(r,dict) for r in rows):raise ValueError("classified schema")
        if classify([{k:r[k] for k in ("id","task","text")} for r in rows])!=rows:raise ValueError("classification integrity")
    def check_registry(reg):
        if not isinstance(reg,dict) or set(reg)!={"version","source_sha256","policies"} or reg["version"]!=VERSION or reg["source_sha256"]!=ns["source_pin"]() or not isinstance(reg["policies"],dict):raise ValueError("registry pin")
        for k,v in reg["policies"].items():
            if not isinstance(v,dict) or set(v)!={"task","kind"} or v["task"] not in strict.CONTRACT or v["kind"] not in ("newline_pairs","equal_duplicate","newline_equal_duplicate") or ns["digest"](v)!=k:raise ValueError("policy pin")
    if i==0:return {"classified":classify(data["records"])}
    if i==3:
        check_registry(data["registry"])
        return ns["plan"](data["records"],data["registry"])
    rows=data["classified"]; check_classified(rows)
    if i==1:return {"proposals":ns["propose"](rows)}
    if i==2:
        p=data["proposals"]
        if not isinstance(p,list) or any(not isinstance(x,dict) for x in p):raise ValueError("candidate schema")
        return {"checked":ns["dry_run"](rows,p)}
    check_registry(data["registry"])
    checked=ns["dry_run"](rows,ns["propose"](rows))
    if checked!=data["checked"]:raise ValueError("unverified replay")
    policies=data["registry"]["policies"]
    eligible=[p for p in checked if policies.get(p["policy_sha256"])==p["profile"]]
    out,count=ns["selective_reexecute"](rows,eligible,policies)
    return {"rows":out,"reexecuted":count,"cached_unchanged":len(out)-count,"state":"PURE_REPLAY","runtime_llm_calls":0}
